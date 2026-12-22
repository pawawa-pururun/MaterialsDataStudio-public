"""Reusable offline reference retrieval and MDS detailed ranking engine."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections import OrderedDict
from dataclasses import asdict
from functools import lru_cache
from threading import Event
from typing import Any, cast

import numpy as np

from materials_data_studio.modules.xrd.mp_database import MaterialsProjectBackend, MPDatabaseManager
from materials_data_studio.modules.xrd.phase_models import (
    CalculationSettings,
    Candidate,
    SearchQuery,
    match_peaks,
)
from materials_data_studio.modules.xrd.phase_score import PreparedPeakScore
from materials_data_studio.modules.xrd.phase_search import CALCULATOR, PhaseSearchService
from materials_data_studio.modules.xrd.qualx_database import (
    QualXCODInorganicBackend,
    ReferenceDatabaseManager,
)
from materials_data_studio.modules.xrd.reference_index import (
    ENGINE_VERSION,
    DatabaseConnection,
    check_stop,
    create_index,
    retrieve,
)


class UserCIFBackend:
    """Index only changed user CIFs, reusing the existing simulation/cache service."""
    def __init__(self, service: PhaseSearchService, settings: CalculationSettings, peaks: list[dict], stop: Event, report=lambda message: None):
        self.service, self.stop = service, stop
        folder = service.store.root / "reference_indexes"
        folder.mkdir(exist_ok=True)
        self.connection = sqlite3.connect(folder / "user.sqlite", timeout=10, factory=DatabaseConnection)
        if not self.connection.execute("SELECT 1 FROM sqlite_master WHERE name='peaks'").fetchone():
            create_index(self.connection)
            self.connection.execute("CREATE TABLE cards (phase_id TEXT PRIMARY KEY, conditions TEXT, candidate TEXT, pattern TEXT, cif TEXT)")
            self.connection.commit()
        library = service.store.library()
        active = {c.identity for c in library}
        conditions = json.dumps({"wavelength": settings.wavelength, "lower": settings.lower, "upper": settings.upper,
                                 "radiation": settings.radiation, "calculator": CALCULATOR}, sort_keys=True)
        self.errors = []
        try:
            for identity, in self.connection.execute("SELECT phase_id FROM cards").fetchall():
                if identity not in active:
                    for table in ("cards", "peaks", "phases"):
                        self.connection.execute(f"DELETE FROM {table} WHERE phase_id=?", (identity,))
            for index, candidate in enumerate(library):
                check_stop(stop)
                cached = self.connection.execute("SELECT conditions FROM cards WHERE phase_id=?", (candidate.identity,)).fetchone()
                if cached and cached[0] == conditions:
                    continue
                report(f"Indexing user CIF {index + 1}/{len(library)}")
                rows, errors = service.calculate([candidate], peaks, settings, stop, report)
                self.errors.extend(errors)
                if not rows:
                    continue
                result = rows[0]
                pattern = result["pattern"]
                ds, intensities = np.array(pattern["d"]), np.array(pattern["intensities"])
                if not len(ds) or len(ds) != len(intensities):
                    self.errors.append(candidate.identity + ": reference d values unavailable")
                    continue
                for table in ("cards", "peaks", "phases"):
                    self.connection.execute(f"DELETE FROM {table} WHERE phase_id=?", (candidate.identity,))
                top = [int(i) for i in np.argsort(intensities)[::-1] if intensities[i] > 0][:16]
                self.connection.execute("INSERT INTO cards VALUES(?,?,?,?,?)", (candidate.identity, conditions,
                                        json.dumps(candidate.to_dict()), json.dumps(pattern), result["cif"]))
                self.connection.execute("INSERT INTO phases VALUES(?,?,?)", (candidate.identity, len(ds), len(top)))
                self.connection.executemany("INSERT INTO peaks VALUES(?,?,?)", [(candidate.identity, rank, float(ds[i])) for rank, i in enumerate(top)])
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            self.close()
            raise

    def close(self) -> None:
        self.connection.close()

    def get_metadata(self, phase_id: str) -> Candidate:
        row = self.connection.execute("SELECT candidate FROM cards WHERE phase_id=?", (phase_id,)).fetchone()
        if row is None:
            raise ValueError("User CIF reference not found")
        return Candidate(**json.loads(row[0]))

    def get_reference_peaks(self, phase_id: str) -> dict:
        row = self.connection.execute("SELECT pattern FROM cards WHERE phase_id=?", (phase_id,)).fetchone()
        if row is None:
            raise ValueError("User CIF reference peaks not found")
        pattern = json.loads(row[0])
        return {"d": np.array(pattern["d"]), "intensities": np.array(pattern["intensities"])}

    def cif(self, phase_id: str) -> str:
        row = self.connection.execute("SELECT cif FROM cards WHERE phase_id=?", (phase_id,)).fetchone()
        return row[0] if row else ""

    def get_database_info(self) -> dict:
        identities = list(self.connection.execute("SELECT phase_id,conditions,candidate FROM cards ORDER BY phase_id"))
        return {"source": "User CIF Library", "phase_count": len(identities), "engine": ENGINE_VERSION,
                "content_hash": hashlib.sha256(json.dumps(identities).encode()).hexdigest(), "snapshot": CALCULATOR}

    def retrieve_candidates(self, peaks: list[dict], constraints: SearchQuery, settings: CalculationSettings,
                            stop: Event, limit: int) -> list[Candidate]:
        ranked = retrieve(self.connection, peaks, settings, stop)
        candidates = []
        for identity, _vote in ranked:
            candidate = self.get_metadata(identity)
            if constraints.accepts(candidate):
                candidates.append(candidate)
                if len(candidates) == limit:
                    break
        return candidates


class ReferenceSearchEngine:
    def __init__(self, service: PhaseSearchService):
        self.service = service
        self._result_cache = OrderedDict()
        self._cache_bytes = 0
        self.last_metrics: dict = {}

    def search(self, peaks: list[dict], query: SearchQuery, settings: CalculationSettings, *, cod=True, user=True,
               mp=False, mp_scale_limit=.01, candidate_limit=1000, result_limit=100, stop: Event | None = None, report=lambda message: None) -> tuple[list[Candidate], list[dict], list[str]]:
        query.validate()
        settings.validate()
        if not 50 <= candidate_limit <= 5000 or not 1 <= result_limit <= 500:
            raise ValueError("Use 50–5,000 retrieval candidates and 1–500 saved results")
        if not np.isfinite(mp_scale_limit) or not 0 <= mp_scale_limit <= .03:
            raise ValueError("MP lattice scale range must be between 0 and 3%")
        stop = stop or Event()
        started = time.perf_counter()
        backends = []
        results, candidates, errors = [], [], []
        metrics = {"engine": ENGINE_VERSION, "retrieval_seconds": 0., "ranking_seconds": 0., "scale_seconds": 0., "peak_read_seconds": 0., "scored": 0}
        scorer = PreparedPeakScore(peaks, settings) if mp else None
        def configured(manager, backend_class):
            info = manager.configuration()
            if not info:
                raise ValueError("not installed")
            return backend_class(info, stop)
        try:
            for enabled, name, factory in (
                (cod, "COD", lambda: configured(ReferenceDatabaseManager(self.service.store), QualXCODInorganicBackend)),
                (user, "User CIF", lambda: UserCIFBackend(self.service, settings, peaks, stop, report)),
                (mp, "Materials Project", lambda: configured(MPDatabaseManager(self.service.store), MaterialsProjectBackend)),
            ):
                if enabled:
                    try:
                        backend = factory()
                        backends.append(backend)
                        if isinstance(backend, UserCIFBackend):
                            errors.extend(backend.errors)
                    except InterruptedError:
                        raise
                    except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
                        errors.append(name + " unavailable; import or verify it in Reference Databases: " + str(exc))
            if not backends:
                raise ValueError("\n".join(errors) or "Select a reference database")
            identities = [backend.get_database_info() for backend in backends]
            key = hashlib.sha256(json.dumps({"databases": identities, "query": asdict(query), "settings": asdict(settings),
                "peaks": peaks, "candidate_limit": candidate_limit, "result_limit": result_limit,
                "mp_scale_limit": mp_scale_limit, "engine": ENGINE_VERSION, "calculator": CALCULATOR}, sort_keys=True).encode()).hexdigest()
            check_stop(stop)
            if not errors and key in self._result_cache:
                self._result_cache.move_to_end(key)
                cached, _size = self._result_cache[key]
                payload = cached
                self.last_metrics = {**payload["metrics"], "cache_hit": True, "total_seconds": time.perf_counter()-started}
                return [Candidate(**c) for c in payload["candidates"]], payload["results"], []
            for backend, info in zip(backends, identities, strict=True):
                report("Retrieving candidates from " + info["source"])
                before = time.perf_counter()
                selected = (backend.retrieve_candidates(peaks, query, settings, stop, candidate_limit, scale_limit=mp_scale_limit)
                            if isinstance(backend, MaterialsProjectBackend) else backend.retrieve_candidates(peaks, query, settings, stop, candidate_limit))
                metrics["retrieval_seconds"] += time.perf_counter() - before
                candidates.extend(selected)
                records = _cards(backend, selected, scorer, settings, mp_scale_limit, stop, metrics)
                for index, (candidate, record, prepared) in enumerate(records):
                    check_stop(stop)
                    try:
                        if isinstance(record, Exception):
                            raise record
                        reference, mp_details = record
                        ds, intensity = np.asarray(reference["d"]), np.asarray(reference["intensities"])
                        scale, scale_penalty = 1., 0.
                        if isinstance(backend, MaterialsProjectBackend):
                            before = time.perf_counter()
                            scale, scale_penalty = select_mp_scale(peaks, ds, intensity, settings, mp_scale_limit, stop, scorer=scorer, prepared=prepared)
                            metrics["scale_seconds"] += time.perf_counter() - before
                            ds = ds * scale
                        argument = settings.wavelength / (2 * ds)
                        valid = (argument > 0) & (argument < 1) & (intensity > 0)
                        positions = np.rad2deg(2 * np.arcsin(argument[valid]))
                        # Keep neighbors that a bounded zero shift may bring inside range.
                        within = (positions + settings.zero_shift >= settings.lower) & (positions + settings.zero_shift <= settings.upper)
                        positions, intensity, ds = positions[within], intensity[valid][within], ds[valid][within]
                        order = np.argsort(positions)
                        pattern = {"positions": positions[order], "intensities": intensity[order], "d": ds[order], "hkl": []}
                        before = time.perf_counter()
                        matched = match_peaks(peaks, pattern["positions"], pattern["intensities"], settings)
                        matched["raw_score"] = matched["score"]
                        matched["score"] = max(0., matched["score"] - scale_penalty)
                        metrics["ranking_seconds"] += time.perf_counter() - before
                        metrics["scored"] += 1
                        provenance = {k: info[k] for k in ("source", "phase_count", "engine", "snapshot", "content_hash", "record_url",
                                                         "format", "calculator", "wavelength", "range", "license", "snapshot_identity") if k in info}
                        results.append({"candidate": candidate.to_dict(), "pattern": pattern, "match": matched, "settings": asdict(settings),
                                        "cif": backend.cif(candidate.identity) if isinstance(backend, UserCIFBackend) else "",
                                        "database": provenance, "calculator": "MDS Match Score / " + ENGINE_VERSION, "adopted": False,
                                        **({"mp_details": mp_details, "lattice_scale": scale, "scale_limit": mp_scale_limit, "scale_penalty": scale_penalty} if isinstance(backend, MaterialsProjectBackend) else {})})
                        if len(results) > result_limit * 2:
                            results.sort(key=lambda result: (-result["match"]["score"], result["candidate"]["identity"]))
                            del results[result_limit:]
                        if index % 20 == 0:
                            report(f"MDS Match Score: {index + 1}/{len(selected)} in {info['source']}")
                    except InterruptedError:
                        raise
                    except (ValueError, KeyError, sqlite3.Error) as exc:
                        errors.append(candidate.identity + ": " + str(exc))
            check_stop(stop)
            results.sort(key=lambda result: (-result["match"]["score"], result["candidate"]["identity"]))
            annotate_results(results)
            retained, used_bytes = [], 0
            for result in results[:result_limit]:
                result["pattern"] = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in result["pattern"].items()}
                size = len(json.dumps(result).encode())
                if used_bytes + size > 12 * 1024**2:
                    errors.append("Saved-result size limit reached; fewer results retained. Narrow the search or result count.")
                    break
                retained.append(result)
                used_bytes += size
            metrics["total_seconds"] = time.perf_counter() - started
            metrics["retrieved"] = len(candidates)
            self.last_metrics = {**metrics, "cache_hit": False}
            from materials_data_studio.core.immutable_json import prepare_revision
            retained = prepare_revision(retained)
            if not errors and not stop.is_set():
                from materials_data_studio.core.immutable_json import freeze
                payload = {"candidates": [c.to_dict() for c in candidates], "results": retained, "metrics": metrics}
                size = len(json.dumps(payload).encode())
                if size <= 24 * 1024**2:
                    while self._result_cache and (self._cache_bytes + size > 24 * 1024**2 or len(self._result_cache) >= 4):
                        _old_key, (_old_payload, old_size) = self._result_cache.popitem(last=False)
                        self._cache_bytes -= old_size
                    self._result_cache[key] = (freeze(payload), size)
                    self._cache_bytes += size
            return candidates, retained, errors
        except sqlite3.OperationalError as exc:
            check_stop(stop)
            raise ValueError("Reference database could not be read: " + str(exc)) from exc
        finally:
            for backend in backends:
                backend.close()


def _cards(backend, selected, scorer, settings, limit, stop, metrics):
    """Prefetch on the SQLite owner thread. Only numeric buffers cross threads."""
    from materials_data_studio.modules.xrd.native_xrd import library, scale_grid

    mp = isinstance(backend, MaterialsProjectBackend)
    batch = mp and limit and scorer is not None and getattr(library(), "mds_scale_grid", None)
    size = 32 if batch else 1
    for start in range(0, len(selected), size):
        records, arrays = [], []
        before = time.perf_counter()
        for candidate in selected[start:start+size]:
            check_stop(stop)
            try:
                record = (backend.get_search_card(candidate.identity) if mp else
                          (backend.get_reference_peaks(candidate.identity), None))
                if batch:
                    d, y = _scale_arrays(np.asarray(record[0]["d"]), np.asarray(record[0]["intensities"]))
                    arrays.append((d, y))
                records.append((candidate, record))
            except (ValueError, KeyError, sqlite3.Error) as exc:
                records.append((candidate, exc))
        metrics["peak_read_seconds"] += time.perf_counter() - before
        prepared = {}
        if arrays:
            before = time.perf_counter()
            grid = np.linspace(1-limit, 1+limit, 21)
            scores = scale_grid(scorer, arrays, settings, grid)
            if scores is not None:
                prepared = {i: (d, y, grid, scores[i]) for i, (d, y) in enumerate(arrays)}
            metrics["scale_seconds"] += time.perf_counter() - before
        i = 0
        for candidate, record in records:
            yield candidate, record, prepared.get(i)
            if not isinstance(record, Exception):
                i += 1


def _scale_arrays(ds, intensity):
    if (ds.ndim != 1 or ds.shape != intensity.shape or not np.isfinite(ds).all()
            or not np.all(ds > 0) or not np.isfinite(intensity).all()):
        raise ValueError("Calculated reflections must be finite with positive d values.")
    order = np.argsort(-ds, kind="stable")
    return np.ascontiguousarray(ds[order], dtype=np.float64), np.ascontiguousarray(intensity[order], dtype=np.float64)


def select_mp_scale(peaks, ds, intensity, settings, limit, stop, *, scorer=None, prepared=None):
    """A bounded isotropic cell correction with an explicit complexity penalty.

    The penalty is a transparent ranking heuristic (2 points per 1% strain),
    not a calibrated physical probability. Fixed instrumental zero shift stays fixed.
    """
    if not limit:
        return 1., 0.
    from scipy.optimize import minimize_scalar
    scorer = scorer or PreparedPeakScore(peaks, settings)
    if prepared is None:
        ds, intensity = _scale_arrays(ds, intensity)
    else:
        ds, intensity = prepared[:2]
    from materials_data_studio.modules.xrd.native_xrd import library
    compiled = library() if ds.ndim == intensity.ndim == 1 and len(ds) and isinstance(scorer, PreparedPeakScore) else None
    native_score = compiled.mds_peak_score if compiled is not None else None
    obs: tuple = ()
    ref: tuple = ()
    if native_score is not None:
        obs = len(scorer.x), scorer.x.ctypes.data, scorer.intensity.ctypes.data
        ref = len(ds), ds.ctypes.data, intensity.ctypes.data
    twice_d = 2 * ds
    positive = intensity > 0
    scores = {}
    def objective(scale):
        check_stop(stop)
        if scale in scores:
            return scores[scale]
        score = native_score(
            *obs, *ref,
            settings.wavelength, scale, settings.lower, settings.upper, settings.zero_shift,
            settings.resolution, settings.tolerance,
        ) if native_score is not None else float("nan")
        if not np.isfinite(score):
            argument = settings.wavelength / (twice_d * scale)
            valid = (argument > 0) & (argument < 1) & positive
            positions = np.rad2deg(2 * np.arcsin(argument[valid]))
            score = scorer.score(positions, intensity[valid])
        scores[scale] = -(score - 200 * abs(scale - 1))
        return scores[scale]
    if prepared is None:
        grid = np.linspace(1 - limit, 1 + limit, 21)
        values = [objective(float(scale)) for scale in grid]
    else:
        grid, batch = prepared[2:]
        values = (200 * np.abs(grid - 1) - batch).tolist()
        for idx in np.flatnonzero(~np.isfinite(batch)):
            values[idx] = objective(float(grid[idx]))
    best = int(np.argmin(values))
    scale, value = float(grid[best]), values[best]
    lower, upper = float(grid[max(0, best - 1)]), float(grid[min(20, best + 1)])
    fitted = cast(Any, minimize_scalar(objective, bounds=(lower, upper), method="bounded", options={"xatol": 1e-6, "maxiter": 25}))
    if fitted.fun < value:
        scale = float(fitted.x)
    return scale, 200 * abs(scale - 1)


@lru_cache(maxsize=1024)
def _reduced_formula(formula):
    from pymatgen.core import Composition
    return Composition(formula).reduced_formula


def annotate_results(results):
    """Keep every identity; mark only conservative possible-equivalence groups."""
    ranks, groups = {}, []
    for result in results:
        card = result["candidate"]
        source = card["source"]
        ranks[source] = ranks.get(source, 0) + 1
        result["source_rank"] = ranks[source]
        result["possible_group"] = ""
        if not card.get("space_group_number") or len(card.get("lattice", [])) != 6:
            continue
        try:
            formula = _reduced_formula(card["formula"])
        except ValueError:
            continue
        cell = np.array(card["lattice"])
        for group in groups:
            if formula == group[0] and card["space_group_number"] == group[1] and np.allclose(cell[:3], group[2][:3], rtol=.02) and np.allclose(cell[3:], group[2][3:], atol=.5):
                result["possible_group"] = group[3]
                group[4]["possible_group"] = group[3]
                break
        else:
            groups.append((formula, card["space_group_number"], cell, "G" + str(len(groups) + 1), result))
