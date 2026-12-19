# Standard template gallery

[English](README.md) · [日本語](README_ja.md)

All 27 templates rendered by Graph Editor using synthetic data generated from equations. Select any figure to enlarge it.

[Using templates](../graph_viewer_manual_en.md#standard-templates) · [Rendering script](render.py)

Examples use **Journal Classic**, the default palette. The XRD condition map uses Viridis for intensity.

## General

| Figure | Inputs and features |
|---|---|
| [![XY plot](xy.png)](xy.png) | **XY plot**<br>Time and signal with one uncertainty per point. |
| [![Line comparison](lines.png)](lines.png) | **Line comparison**<br>Two decay curves on a common time axis. |
| [![Scatter plot](scatter.png)](scatter.png) | **Scatter plot**<br>Two point series distinguished by circles and squares. |
| [![Stick spectrum](sticks.png)](sticks.png) | **Stick spectrum**<br>Peak positions and intensities drawn from zero. |

## X-ray diffraction

| Figure | Inputs and features |
|---|---|
| [![XRD stacked scans](xrd_stack.png)](xrd_stack.png) | **XRD stacked scans**<br>Three offset scans with shifting peaks. |
| [![XRD · Parent structure comparison](xrd_parent.png)](xrd_parent.png) | **XRD · Parent structure comparison**<br>Three scans above a synthetic parent reference supplied as a peak table. |
| [![XRD condition map](xrd_map.png)](xrd_map.png) | **XRD condition map**<br>Angle, temperature and intensity columns reveal peak shifts. |
| [![XRD Rietveld display](xrd_rietveld.png)](xrd_rietveld.png) | **XRD Rietveld display**<br>Supplied observed and calculated profiles, reflection positions and their difference. No refinement is performed. |

## Magnetism

| Figure | Inputs and features |
|---|---|
| [![MPMS ZFC / FC molar susceptibility](mpms_zfc_fc.png)](mpms_zfc_fc.png) | **MPMS ZFC / FC molar susceptibility**<br>Temperature, field, moments and mass inputs give ZFC and FC molar susceptibility. |
| [![MPMS · Curie–Weiss](inverse_chi.png)](inverse_chi.png) | **MPMS · Curie–Weiss**<br>Inverse corrected susceptibility with a supplied Curie–Weiss line. |
| [![MPMS · M–H](mh.png)](mh.png) | **MPMS · M–H**<br>Forward and reverse field sweeps with a low-field hysteresis inset. |

## Heat capacity

| Figure | Inputs and features |
|---|---|
| [![PPMS · Cp–T](cp_t.png)](cp_t.png) | **PPMS · Cp–T**<br>Two molar heat capacity curves with displaced peaks. |
| [![PPMS Cp/T versus T²](ppms_cp.png)](ppms_cp.png) | **PPMS Cp/T versus T²**<br>Cp/T derived from temperature, heat capacity, uncertainties and mass inputs against a supplied model. |

## Transport

| Figure | Inputs and features |
|---|---|
| [![PPMS · ρ–T](rho_t.png)](rho_t.png) | **PPMS · ρ–T**<br>Two resistivity curves crossing as temperature rises. |
| [![Magnetoresistance](mr.png)](mr.png) | **Magnetoresistance**<br>Magnetoresistance relative to zero-field resistance. |
| [![Hall · ±H](hall.png)](hall.png) | **Hall · ±H**<br>Antisymmetric signal from paired opposite-field sweeps. |
| [![Arrhenius](arrhenius.png)](arrhenius.png) | **Arrhenius**<br>Log resistivity versus 1000/T. |
| [![3D Mott VRH](vrh.png)](vrh.png) | **3D Mott VRH**<br>Log resistivity versus temperature raised to −1/4. |
| [![Carrier density](carrier.png)](carrier.png) | **Carrier density**<br>Carrier density spanning several decades on a log axis. |
| [![Carrier mobility](mobility.png)](mobility.png) | **Carrier mobility**<br>Mobility decreasing with temperature. |

## Electronic and vibrational structure

| Figure | Inputs and features |
|---|---|
| [![Bands + DOS](bands.png)](bands.png) | **Bands + DOS**<br>Bands along a path and density of states sharing an energy axis. |
| [![Phonon dispersion](phonon.png)](phonon.png) | **Phonon dispersion**<br>Two phonon branches along a path. |

## Electrochemistry, spectroscopy and optics

| Figure | Inputs and features |
|---|---|
| [![Nyquist](nyquist.png)](nyquist.png) | **Nyquist**<br>Real and imaginary impedance plotted at equal scale. |
| [![Raman](raman.png)](raman.png) | **Raman**<br>Two offset spectra against Raman shift. |
| [![XPS](xps.png)](xps.png) | **XPS**<br>Observations, model, background and component on a descending binding-energy axis, with residuals below. |
| [![Tauc · direct](tauc.png)](tauc.png) | **Tauc · direct**<br>Photon energy and absorption coefficient transformed using the direct-transition square. |
| [![Tauc · indirect](tauc_indirect.png)](tauc_indirect.png) | **Tauc · indirect**<br>Indirect-transition example using the square root of the product. |
