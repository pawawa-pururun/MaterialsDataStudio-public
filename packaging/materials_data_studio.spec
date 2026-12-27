# -*- mode: python ; coding: utf-8 -*-

import ast
import os
import re
import runpy
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

project_root = os.path.abspath(os.path.join(SPECPATH, ".."))
source_root = os.path.join(project_root, "src")
sys.path.insert(0, source_root)
try:
    distribution("orjson")
except PackageNotFoundError:
    pass
else:
    raise RuntimeError("Unsafe orjson distribution present. Use the locked MDS uv environment.")
runpy.run_path(os.path.join(project_root, "scripts", "render_graph_previews.py"))["ensure_assets"](Path(project_root))
datas = [
    (os.path.join(project_root, "resources"), "resources"),
    (os.path.join(project_root, "LICENSE"), "."),
    (os.path.join(project_root, "THIRD_PARTY_NOTICES.md"), "."),
    (os.path.join(project_root, "docs", "user_manual.md"), "docs"),
    (os.path.join(project_root, "docs", "user_manual_en.md"), "docs"),
    (os.path.join(project_root, "docs", "graph_viewer_manual.md"), "docs"),
    (os.path.join(project_root, "docs", "graph_viewer_manual_en.md"), "docs"),
]
# This tree is prepared from the exact build environment and checksum-pinned
# upstream Qt sources; dependency metadata alone is not a redistribution notice.
legal_root = os.environ.get("MDS_LEGAL_DIR") or os.path.join(project_root, ".test-tmp", "legal")
if not os.path.isfile(os.path.join(legal_root, "inventory.json")):
    raise ValueError("Run scripts/collect_licenses.py before PyInstaller")
datas.append((legal_root, "licenses"))
for user_document in ("index.md", "installation.md", "installation_ja.md",
                      "reference_databases.md", "reference_databases_ja.md",
                      "building_and_licenses.md", "building_and_licenses_ja.md",
                      "cross_platform.md", "cross_platform_en.md"):
    datas.append((os.path.join(project_root, "docs", user_document), "docs"))
# Publish only referenced images, not unrelated or OneDrive-conflict files.
manual_images = set()
for language_file in ("user_manual.md", "user_manual_en.md", "graph_viewer_manual.md", "graph_viewer_manual_en.md"):
    with open(os.path.join(project_root, "docs", language_file), encoding="utf-8") as stream:
        manual_images.update(re.findall(r"!\[[^\]]*\]\((screenshots/[^)]+\.png)\)", stream.read()))
for relative in sorted(manual_images):
    image_path = os.path.abspath(os.path.join(project_root, "docs", relative))
    image_root = os.path.abspath(os.path.join(project_root, "docs", "screenshots"))
    if not image_path.startswith(image_root + os.sep) or not os.path.isfile(image_path):
        raise ValueError("Invalid manual screenshot reference")
    datas.append((image_path, "docs/screenshots"))
xrd_filename = {"win32": "mds_xrd.dll", "darwin": "libmds_xrd.dylib", "linux": "libmds_xrd.so"}[sys.platform]
xrd_library = os.path.join(source_root, "materials_data_studio", "modules", "xrd", xrd_filename)
rust_notices = os.path.join(project_root, ".test-tmp", "native-xrd-notices")
if not os.path.isfile(xrd_library) or not os.path.isfile(os.path.join(rust_notices, "COPYRIGHT-library.html")):
    raise ValueError("Run scripts/build_native_xrd.py before PyInstaller")
binaries = [(xrd_library, "materials_data_studio/modules/xrd")]
if sys.platform == "win32":
    rhi_dir = Path(project_root) / ".test-tmp/rhi"
    destination = "materials_data_studio/plotting"
    binaries.append((str(rhi_dir / "plot_core.dll"), destination))
    for shader in ("plot.vert.qsb", "plot.frag.qsb"):
        datas.append((str(rhi_dir / shader), destination))
datas.append((rust_notices, "licenses/rust-xrd"))
datas += copy_metadata("pymatgen")
# Figure.savefig selects vector backends dynamically. Include them explicitly
# so PDF/SVG export works in the frozen application, not only in development.
hiddenimports = ["matplotlib.backends.backend_pdf", "matplotlib.backends.backend_svg", "matplotlib.backends.backend_ps"]
# PyInstaller's standard hooks collect Qt, Matplotlib, NumPy, SciPy, pandas,
# h5py, and extension binaries from imports. Pymatgen has a very broad optional
# module tree, so collecting the whole distribution also bundled Plotly,
# chemistry-environment databases, examples, and unrelated simulation formats.
# Only the data used by Element, symmetry/CIF parsing, and powder XRD is needed.
datas += collect_data_files(
    "pymatgen",
    includes=[
        "py.typed",
        "core/*.json",
        "core/*.json.gz",
        "core/*.yaml",
        "symmetry/*.json",
        "symmetry/*.yaml",
        "symmetry/*.sqlite",
        "analysis/diffraction/*.json",
    ],
)
# h5py ships an official PyInstaller hook that collects its compiled extensions and
# HDF5 DLLs. Avoid collect_all here because it would also bundle h5py's test suite.
h5py_distribution = distribution("h5py")
for license_file in h5py_distribution.files or ():
    normalized = str(license_file).replace("\\", "/")
    marker = ".dist-info/licenses/"
    if marker not in normalized:
        continue
    relative = normalized.split(marker, 1)[1]
    datas.append(
        (
            str(h5py_distribution.locate_file(license_file)),
            os.path.join("licenses", "h5py", os.path.dirname(relative)),
        )
    )
igor2_distribution = distribution("igor2")
for license_file in igor2_distribution.files or ():
    normalized = str(license_file).replace("\\", "/")
    if not normalized.endswith("licenses/LICENSE"):
        continue
    datas.append((str(igor2_distribution.locate_file(license_file)), "licenses/igor2"))

native_mac = sys.platform == "darwin"
mac_exclusions = [
    "PySide2", "PyQt5", "PyQt6",
    "materials_data_studio.app", "materials_data_studio.bootstrap", "materials_data_studio.ui.main_window",
    "materials_data_studio.tools.launcher", "materials_data_studio.tools.graph_history", "materials_data_studio.tools.graph_drawing",
    "materials_data_studio.tools.graph_anova_power", "materials_data_studio.tools.graph_export",
    "materials_data_studio.modules.xrd.widget", "materials_data_studio.modules.xrd.phase_window",
    "materials_data_studio.modules.xrd.peak_fitting.fitting_window",
    "materials_data_studio.modules.mpms.widget", "materials_data_studio.modules.ppms.widget",
    "matplotlib.backends.backend_qt", "matplotlib.backends.backend_qtagg", "matplotlib.backends.qt_compat",
] if native_mac else []

a = Analysis(
    [os.path.join(source_root, "materials_data_studio", "macos_worker.py" if native_mac else "__main__.py")],
    pathex=[source_root],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={"matplotlib": {"backends": ["Agg"]}} if native_mac else {},
    runtime_hooks=[],
    # Optional visualization, notebook, test, and OpenGL trees are not used by
    # the desktop application. Explicit exclusions prevent transitive imports
    # in pymatgen/pyqtgraph from restoring hundreds of MiB removed above.
    excludes=mac_exclusions + [
        # GHSA-rr9w-vmjp-9cg9: MDS uses Pillow codecs but not ImageMath.
        "PIL.ImageMath",
        "PIL._imagingmath",
        # PDF review belongs to the optional source-only MCP server.
        "pypdf",
        "tkinter",
        "pytest",
        "_pytest",
        "plotly",
        "narwhals",
        "IPython",
        "jupyter",
        "notebook",
        "OpenGL",
    ],
    noarchive=False,
)
if native_mac:
    for name, source, kind in a.pure:
        if any(name == item or name.startswith(item + ".") for item in mac_exclusions):
            raise ValueError("Unexpected desktop UI module: " + name)
        # Catch future imports of desktop-only views through optional helpers.
        if name.startswith("materials_data_studio.") and source and source.endswith(".py"):
            for node in ast.parse(Path(source).read_bytes()).body:
                if isinstance(node, ast.ImportFrom):
                    roots = [(node.module or "").split(".")[0]]
                elif isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                else:
                    continue
                if set(roots).intersection(mac_exclusions):
                    raise ValueError("Unexpected UI dependency in " + name)
if any(name == "PIL.ImageMath" or name.split(".")[0] == "pypdf" for name, _, _ in a.pure) or any(
    Path(name).name.lower().startswith(("_imagingmath.", "orjson.")) for name, _, _ in a.binaries
):
    raise RuntimeError("Unexpected native JSON, pypdf or Pillow ImageMath code in the desktop build")
pyz = PYZ(a.pure)
platform_options = {}
if sys.platform == "win32":
    platform_options["version"] = os.path.join(project_root, "packaging", "version_info.txt")
if sys.platform == "darwin":
    platform_options["codesign_identity"] = os.environ.get("MDS_MAC_SIGN_IDENTITY") or None
    platform_options["entitlements_file"] = os.path.join(project_root, "packaging", "macos_entitlements.plist")
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MaterialsDataStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=os.path.join(project_root, "resources", "icons", "materials-data-studio.ico"),
    **platform_options,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="MaterialsDataStudio",
)
if sys.platform == "darwin":
    from materials_data_studio.integrations.macos_release import UPDATE_REPOSITORY_KEY, build_update_repository

    with open(os.path.join(source_root, "materials_data_studio", "version.py"), encoding="utf-8") as stream:
        app_version = re.search(r'__version__\s*=\s*"([^"]+)"', stream.read()).group(1)
    release_version = os.environ.get("MDS_MAC_RELEASE_VERSION", app_version)
    app_version = release_version.split("-", 1)[0]
    bundle = BUNDLE(
        coll,
        name="Materials Data Studio.app",
        icon=os.path.join(project_root, "resources", "icons", "materials-data-studio.ico"),
        bundle_identifier="org.kageyamalab.MaterialsDataStudio",
        codesign_identity=os.environ.get("MDS_MAC_SIGN_IDENTITY") or None,
        entitlements_file=os.path.join(project_root, "packaging", "macos_entitlements.plist"),
        info_plist={
            "CFBundleShortVersionString": app_version,
            "CFBundleVersion": app_version,
            "MDSReleaseVersion": release_version,
            UPDATE_REPOSITORY_KEY: build_update_repository(),
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": os.environ.get("MACOSX_DEPLOYMENT_TARGET", "13.0"),
            "CFBundleDocumentTypes": [
                {"CFBundleTypeName": "MDS Session", "CFBundleTypeRole": "Editor", "LSItemContentTypes": ["org.kageyamalab.mds-session"]},
                {"CFBundleTypeName": "MDS Graph", "CFBundleTypeRole": "Editor", "LSItemContentTypes": ["org.kageyamalab.mds-graph"]},
            ],
            "UTExportedTypeDeclarations": [
                {"UTTypeIdentifier": "org.kageyamalab.mds-session", "UTTypeDescription": "Materials Data Studio Session", "UTTypeConformsTo": ["public.data"], "UTTypeTagSpecification": {"public.filename-extension": ["mdss", "mdsession"]}},
                {"UTTypeIdentifier": "org.kageyamalab.mds-graph", "UTTypeDescription": "Materials Data Studio Graph", "UTTypeConformsTo": ["public.data"], "UTTypeTagSpecification": {"public.filename-extension": ["mdsg"]}},
            ],
        },
    )
