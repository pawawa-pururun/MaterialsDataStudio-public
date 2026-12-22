mod native_numeric_text;
mod native_phase_match;

use std::slice;

// Inputs come from contiguous, caller-owned float64 buffers via native_xrd.py.
// The diffraction kernel uses the same coefficient table, occupancy and
// Lorentz-polarization conventions as the reference implementation.
#[no_mangle]
pub unsafe extern "C" fn mds_diffraction(
    reflections: usize,
    hkl: *const f64,
    lengths: *const f64,
    atoms: usize,
    stride: usize,
    parameters: *const f64,
    wavelength: f64,
    angles: *mut f64,
    intensity: *mut f64,
) {
    let hkls = slice::from_raw_parts(hkl, reflections * 3);
    let lengths = slice::from_raw_parts(lengths, reflections);
    let parameters = slice::from_raw_parts(parameters, atoms * stride);
    let angles = slice::from_raw_parts_mut(angles, reflections);
    let intensity = slice::from_raw_parts_mut(intensity, reflections);
    let fill = |first: usize, angles: &mut [f64], intensity: &mut [f64]| {
        for (i, (h, &length)) in hkls[first*3..].chunks_exact(3).zip(&lengths[first..]).take(angles.len()).enumerate() {
            let theta = (wavelength * length / 2.0).asin();
            let s2 = (length / 2.0).powi(2);
            let mut real = 0.0;
            let mut imaginary = 0.0;
            for atom in parameters.chunks_exact(stride) {
                let scattering = atom[0] - 41.78214 * s2 * atom[5..].chunks_exact(2)
                    .map(|c| c[0] * (-c[1] * s2).exp()).sum::<f64>();
                let phase = 2.0 * std::f64::consts::PI *
                    (h[0] * atom[1] + h[1] * atom[2] + h[2] * atom[3]);
                let (sin, cos) = phase.sin_cos();
                let amplitude = scattering * atom[4];
                real += amplitude * cos;
                imaginary += amplitude * sin;
            }
            let lorentz = (1.0 + (2.0 * theta).cos().powi(2)) /
                (theta.sin().powi(2) * theta.cos());
            angles[i] = (2.0 * theta).to_degrees();
            intensity[i] = (real * real + imaginary * imaginary) * lorentz;
        }
    };
    if reflections.saturating_mul(atoms) < 100_000 || reflections < 8 {
        fill(0, angles, intensity);
    } else {
        let chunk = reflections.div_ceil(4);
        let complete = std::thread::scope(|scope| {
            for (i,(a,y)) in angles.chunks_mut(chunk).zip(intensity.chunks_mut(chunk)).enumerate() {
                let task = &fill;
                if std::thread::Builder::new().spawn_scoped(scope, move || task(i*chunk,a,y)).is_err() {
                    return false;
                }
            }
            true
        });
        if !complete { fill(0, angles, intensity); }
    }
}

// The input is sorted by reciprocal length (and therefore angle).
// Return group boundaries and sums in reflection order.
#[no_mangle]
pub unsafe extern "C" fn mds_group_reflections(
    count: usize,
    angles: *const f64,
    intensity: *const f64,
    tolerance: f64,
    starts: *mut usize,
    summed: *mut f64,
) -> usize {
    let angles = slice::from_raw_parts(angles, count);
    let intensity = slice::from_raw_parts(intensity, count);
    let starts = slice::from_raw_parts_mut(starts, count);
    let summed = slice::from_raw_parts_mut(summed, count);
    let mut groups = 0;
    for (index, (&angle, &weight)) in angles.iter().zip(intensity).enumerate() {
        if index > 0 && angle < angles[index - 1] {
            return 0;
        }
        if groups > 0 {
            let delta = angle - angles[starts[groups - 1]];
            if (delta - tolerance).abs() < 1e-11 ||
                (groups > 1 && (angle - angles[starts[groups - 2]] - tolerance).abs() < 1e-11) {
                return 0;
            }
            if delta < tolerance {
                summed[groups - 1] += weight;
                continue;
            }
        }
        starts[groups] = index;
        summed[groups] = weight;
        groups += 1;
    }
    groups
}

// Most small matching problems have disjoint stars: one observation may
// have several candidates or vice versa. Solve those directly. Return NaN
// for coupled choices/ties so SciPy keeps its reference assignment semantics.
#[no_mangle]
pub unsafe extern "C" fn mds_peak_score(
    observed: usize,
    x: *const f64,
    oi: *const f64,
    count: usize,
    ds: *const f64,
    intensities: *const f64,
    wavelength: f64,
    scale: f64,
    lower: f64,
    upper: f64,
    shift: f64,
    resolution: f64,
    tolerance: f64,
) -> f64 {
    let x = slice::from_raw_parts(x, observed);
    let oi = slice::from_raw_parts(oi, observed);
    let ds = slice::from_raw_parts(ds, count);
    let intensities = slice::from_raw_parts(intensities, count);
    let mut groups: Vec<(f64, f64, f64)> = Vec::with_capacity(count.min(4000));
    let mut previous = None;
    for (&d, &strength) in ds.iter().zip(intensities) {
        let arg = wavelength / (2.0 * d * scale);
        if strength <= 0.0 || arg <= 0.0 || arg >= 1.0 {
            continue;
        }
        let p = (2.0 * arg.asin()).to_degrees() + shift;
        if (p - lower).abs() < 1e-11 || (p - upper).abs() < 1e-11 {
            return f64::NAN;
        }
        if p < lower || p > upper {
            continue;
        }
        if previous.is_some_and(|last: f64| (last - p).abs() < 1e-12) {
            return f64::NAN;
        }
        previous = Some(p);
        if let Some(group) = groups.last_mut() {
            if ((p - group.2) - resolution).abs() < 1e-11 {
                return f64::NAN;
            }
            if p - group.2 <= resolution {
                let total = group.1 + strength;
                group.0 = (group.0 * group.1 + p * strength) / total;
                group.1 = total;
                continue;
            }
        }
        groups.push((p, strength, p));
    }
    if groups.is_empty() {
        return 0.0;
    }
    if groups.len() > 4000 || !oi.iter().any(|&v| v > 0.0) {
        return f64::NAN;
    }
    let max = groups.iter().map(|g| g.1).fold(0.0, f64::max);
    if !max.is_finite() || max <= 0.0 {
        return f64::NAN;
    }
    let mut total_pi = 0.0;
    for group in &mut groups {
        group.1 /= max;
        total_pi += group.1;
    }
    let mut best: Vec<Option<(usize, f64, f64)>> = vec![None; observed];
    let mut rows = vec![0; observed];
    let mut columns = vec![0; groups.len()];
    for (r, &position) in x.iter().enumerate() {
        let start = groups.partition_point(|g| g.0 < position - tolerance - 1e-11);
        for c in start..groups.len() {
            let delta = position - groups[c].0;
            if delta < -tolerance - 1e-11 {
                break;
            }
            if (delta.abs() - tolerance).abs() < 1e-11 {
                return f64::NAN;
            }
            let amplitude = (oi[r] * groups[c].1).sqrt();
            let agreement = (-0.5 * (delta / tolerance).powi(2)).exp();
            let weight = amplitude * agreement;
            if weight > 0.0 {
                rows[r] += 1;
                columns[c] += 1;
                match best[r] {
                    Some((_, old, _)) if weight == old => return f64::NAN,
                    Some((_, old, _)) if weight < old => {}
                    _ => best[r] = Some((c, weight, agreement)),
                }
            }
        }
    }
    let mut winners: Vec<Option<(usize, f64, f64)>> = vec![None; groups.len()];
    for (r, item) in best.into_iter().enumerate() {
        if rows[r] > 1 {
            let start = groups.partition_point(|g| g.0 < x[r] - tolerance - 1e-11);
            if (start..groups.len()).take_while(|&c| groups[c].0 <= x[r] + tolerance + 1e-11)
                .any(|c| columns[c] > 1) {
                return f64::NAN;
            }
        }
        if let Some((c, weight, agreement)) = item {
            match winners[c] {
                Some((_, old, _)) if weight == old => return f64::NAN,
                Some((_, old, _)) if weight < old => {}
                _ => winners[c] = Some((r, weight, agreement)),
            }
        }
    }
    let mut pair_sum = 0.0;
    let mut agreement_sum = 0.0;
    let mut covered_o = 0.0;
    let mut covered_p = 0.0;
    let mut a_sq = 0.0;
    let mut b_sq = 0.0;
    let mut dot = 0.0;
    for (c, pair) in winners.into_iter().enumerate() {
        if let Some((r, weight, agreement)) = pair {
            let a = oi[r];
            let b = groups[c].1;
            pair_sum += (a * b).sqrt();
            agreement_sum += weight;
            covered_o += a;
            covered_p += b;
            a_sq += a * a;
            b_sq += b * b;
            dot += a * b;
            debug_assert!(agreement > 0.0);
        }
    }
    if pair_sum == 0.0 {
        return 0.0;
    }
    let coverage = covered_o / oi.iter().sum::<f64>();
    let predicted = covered_p / total_pi;
    let cosine = dot / (a_sq.sqrt() * b_sq.sqrt());
    let intensity = cosine * (coverage * predicted).sqrt();
    100.0 * (0.35 * agreement_sum / pair_sum * predicted + 0.30 * coverage +
        0.20 * predicted + 0.15 * intensity)
}

// One contiguous matrix, split only between reflections. The Lorentzian
// tails must cover the entire axis, even far outside the Gaussian window.
#[no_mangle]
pub unsafe extern "C" fn mds_profiles(
    n: usize, axis: *const f64, rows: usize, centers: *const f64,
    secondary: *const f64, ratio: f64, width: f64, eta: f64, output: *mut f64,
) {
    let x = slice::from_raw_parts(axis, n);
    let a = slice::from_raw_parts(centers, rows);
    let b = slice::from_raw_parts(secondary, rows);
    let result = slice::from_raw_parts_mut(output, rows * n);
    let g = 2.0 * std::f64::consts::LN_2.sqrt() / (width * std::f64::consts::PI.sqrt());
    let l = 2.0 / (std::f64::consts::PI * width);
    let gaussian = |v: f64, c: f64| {
        let z = (v-c)/width;
        (1.0-eta) * (g * (-4.0 * std::f64::consts::LN_2 * (z*z)).exp())
    };
    let fill = |start: usize, out: &mut [f64]| {
        for (j, row) in out.chunks_exact_mut(n).enumerate() {
            let (p, q) = (a[start+j], b[start+j]);
            let double = q.is_finite() && ratio > 0.0;
            let lorentz = |v: f64, c: f64| {
                let z = (v-c)/width;
                eta * (l / (1.0 + 4.0 * (z*z)))
            };
            // Straight-line loops allow LLVM to vectorize on x64 and ARM.
            if double {
                for (dest,&v) in row.iter_mut().zip(x) {
                    *dest = lorentz(v,p) + ratio * lorentz(v,q);
                }
            } else {
                for (dest,&v) in row.iter_mut().zip(x) { *dest = lorentz(v,p); }
            }
            for (c,weight) in [(p,1.0),(q,ratio)] {
                if !c.is_finite() || weight == 0.0 || eta == 1.0 {continue}
                let lo = x.partition_point(|&v| v < c-17.*width);
                let hi = x.partition_point(|&v| v < c+17.*width);
                for i in lo..hi { row[i] += weight * gaussian(x[i], c); }
            }
            if ratio > 0.0 { for v in row { *v /= 1.0 + ratio; } }
        }
    };
    if result.len() < 500_000 || rows < 4 {
        fill(0, result);
    } else {
        let block = rows.div_ceil(4);
        let complete = std::thread::scope(|scope| {
            for (j,chunk) in result.chunks_mut(block*n).enumerate() {
                let task = &fill;
                if std::thread::Builder::new().spawn_scoped(scope, move || task(j*block, chunk)).is_err() {
                    return false;
                }
            }
            true
        });
        if !complete { fill(0, result); }
    }
}

#[no_mangle]
pub unsafe extern "C" fn mds_broaden(
    n: usize, axis: *const f64, count: usize, centers: *const f64,
    amps: *const f64, widths: *const f64, output: *mut f64,
) {
    let x = slice::from_raw_parts(axis, n);
    let out = slice::from_raw_parts_mut(output, n);
    let a = slice::from_raw_parts(centers, count);
    let y = slice::from_raw_parts(amps, count);
    let w = slice::from_raw_parts(widths, count);
    // Partition output pixels, never reflections: every pixel retains the
    // original summation order and no per-thread spectrum is needed.
    let fill = |first: usize, dest: &mut [f64]| {
        let axis = &x[first..first+dest.len()];
        for j in 0..count {
            let left = a[j]-6.*w[j];
            let right = a[j]+6.*w[j];
            if right < axis[0] || left > axis[axis.len()-1] {continue}
            let lo = axis.partition_point(|&v| v < left);
            let hi = axis.partition_point(|&v| v <= right);
            for i in lo..hi {
                let z = (axis[i]-a[j])/w[j];
                dest[i] += y[j] * (-0.5 * (z*z)).exp();
            }
        }
    };
    if n == 0 {return}
    if count < 1500 || n < 4096 {
        fill(0, out);
    } else {
        let chunk = n.div_ceil(4);
        let complete = std::thread::scope(|scope| {
            out.chunks_mut(chunk).enumerate().all(|(j, part)| {
                let task = &fill;
                std::thread::Builder::new().spawn_scoped(scope, move || task(j*chunk, part)).is_ok()
            })
        });
        if !complete {
            out.fill(0.);
            fill(0, out);
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn mds_scale_grid(
    observed: usize, x: *const f64, oi: *const f64, count: usize,
    ds: *const f64, intensity: *const f64, wavelength: f64, lower: f64,
    upper: f64, shift: f64, resolution: f64, tolerance: f64,
    scales: *const f64, length: usize, offsets: *const usize, cards: usize, output: *mut f64,
) {
    let scales = slice::from_raw_parts(scales, length);
    let scores = slice::from_raw_parts_mut(output, cards * length);
    let boundaries = slice::from_raw_parts(offsets, cards+1);
    let x = slice::from_raw_parts(x, observed);
    let oi = slice::from_raw_parts(oi, observed);
    let ds = slice::from_raw_parts(ds, count);
    let intensity = slice::from_raw_parts(intensity, count);
    let fill = |first: usize, out: &mut [f64]| {
        for (j, row) in out.chunks_exact_mut(length).enumerate() {
            let start = boundaries[first+j];
            let end = boundaries[first+j+1];
            for (s, dest) in scales.iter().zip(row) {
                *dest = mds_peak_score(observed, x.as_ptr(), oi.as_ptr(), end-start,
                    ds[start..end].as_ptr(), intensity[start..end].as_ptr(), wavelength, *s,
                    lower, upper, shift, resolution, tolerance);
            }
        }
    };
    if cards < 4 || count < 1024 {
        fill(0, scores);
    } else {
        let chunk = cards.div_ceil(4);
        let complete = std::thread::scope(|scope| {
            for (j, rows) in scores.chunks_mut(chunk * length).enumerate() {
                let task = &fill;
                if std::thread::Builder::new().spawn_scoped(scope, move || task(j*chunk, rows)).is_err() {
                    return false;
                }
            }
            true
        });
        if !complete { fill(0, scores); }
    }
}

// The optimizer needs an owned residual for each trial, including non-contiguous masks.
#[no_mangle]
pub unsafe extern "C" fn mds_residual(
    n: usize, calc: *const f64, mask: *const u8, count: usize, observed: *const f64,
    root_weights: *const f64, result: *mut f64,
) -> bool {
    let calc = slice::from_raw_parts(calc, n);
    let mask = slice::from_raw_parts(mask, n);
    let observed = slice::from_raw_parts(observed, count);
    let weights = slice::from_raw_parts(root_weights, count);
    let out = slice::from_raw_parts_mut(result, count);
    let mut j = 0;
    for (&value, &selected) in calc.iter().zip(mask) {
        if selected != 0 {
            if j == count { return false; }
            out[j] = (value - observed[j]) * weights[j];
            j += 1;
        }
    }
    j == count
}
