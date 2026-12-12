/* RAECN physics core: browser twin of the Python package (raecn/engine.py, scenarios.py,
 * models/electromagnetic.py, models/piezo.py, models/coil_link.py, models/array.py,
 * materials.py, signals/sources.py). tests/test_web_twin.py keeps the two in step.
 *
 * Time domain: fixed-step RK4 with every energy flow carried as an extra state, so the
 * ledger closes to integrator accuracy. Stiff electrical states fall back to their
 * algebraic limit (coil L or piezo Cp negligible); SSHI inversions are applied at the
 * step where the velocity changes sign. */
const RAECN = (() => {
  const TAU = 2 * Math.PI, G0 = 9.80665;
  const c = (re, im = 0) => ({ re, im });
  const add = (a, b) => c(a.re + b.re, a.im + b.im);
  const sub = (a, b) => c(a.re - b.re, a.im - b.im);
  const mul = (a, b) => c(a.re * b.re - a.im * b.im, a.re * b.im + a.im * b.re);
  const div = (a, b) => { const d = b.re * b.re + b.im * b.im; return c((a.re * b.re + a.im * b.im) / d, (a.im * b.re - a.re * b.im) / d); };
  const abs2 = a => a.re * a.re + a.im * a.im;

  /* ======================= Electromagnetic (magnet + coil) ======================= */
  // Copper 0.393 %/°C from 20 °C (IACS); N-grade NdFeB remanence -0.12 %/°C. Mirrors materials.py.
  const CU_A = 0.00393, BR_A = -0.0012, NDFEB_MAX = 80;
  const EM_T_SRC = "Coil: copper resistance rises 0.393 %/°C from 20 °C (International Annealed Copper Standard; NBS Handbook 100). Magnet: standard N-grade NdFeB loses 0.12 %/°C of its remanence (reversible, 20-100 °C; Arnold Magnetics and Goudsmit datasheets), so Bl falls by the same fraction. Rated to 80 °C.";
  const emTemp = T => [1 + BR_A * (T - 25), (1 + CU_A * (T - 20)) / (1 + CU_A * 5)];
  const tfS = (s, pct) => 1 + (pct || 0) / 100 * (s.temperature_c - 25);
  function device(s) {
    const m = s.mass_g / 1000, wn = TAU * s.resonant_freq_hz, k0 = m * wn * wn;
    const cm = Math.sqrt(k0 * m) / s.quality_factor, ks = tfS(s, s.tc_stiffness_pct_per_c);
    if (ks <= 0) throw new Error('Stiffness temperature factor must stay positive');
    const [fbl, fr] = s.use_temperature_data !== false ? emTemp(s.temperature_c) : [1, 1];
    const rc = s.coil_resistance_ohm * fr, rl = s.load_resistance_ohm;
    return { m, k: k0 * ks, cm, bl: s.coupling_bl * fbl, rc, rl, rt: rc + rl, L: s.coil_inductance_mh / 1000 };
  }
  const optimalLoad = s => { const d = device(s); return d.rc + d.bl * d.bl / d.cm; };
  const driveFreq = s => s.em_drive_freq_hz || s.vibration_freq_hz;
  function steady(d, f, F, V) {
    const w = TAU * f, ze = c(d.rt, w * d.L), zm = c(d.k - d.m * w * w, w * d.cm);
    const jw = c(0, w), bl = c(d.bl);
    const num = sub(c(F), div(mul(bl, c(V)), ze));
    const den = add(zm, div(mul(jw, c(d.bl * d.bl)), ze));
    const disp = div(num, den), vel = mul(jw, disp), cur = div(add(mul(bl, vel), c(V)), ze);
    return { disp: Math.sqrt(abs2(disp)), vel: Math.sqrt(abs2(vel)), pMech: 0.5 * d.cm * abs2(vel), pCoil: 0.5 * d.rc * abs2(cur),
      pDel: 0.5 * d.rl * abs2(cur), pInF: 0.5 * F * vel.re, pInV: 0.5 * V * cur.re };
  }
  function finish(r) {
    const tin = Math.max(r.p_in_vibration_w, 0) + Math.max(r.p_in_em_drive_w, 0);
    r.efficiency = tin > 0 ? r.p_delivered_w / tin : 0;
    return r;
  }
  function emPhasor(s) {
    const d = device(s), F = -d.m * s.vibration_accel_m_s2, V = s.em_drive_voltage_v, fd = driveFreq(s);
    const parts = (V && Math.abs(fd - s.vibration_freq_hz) > 1e-9)
      ? [steady(d, s.vibration_freq_hz, F, 0), steady(d, fd, 0, V)] : [steady(d, s.vibration_freq_hz, F, V)];
    const t = key => parts.reduce((a, p) => a + p[key], 0), pin = t('pInF') + t('pInV');
    return finish({ p_in_vibration_w: t('pInF'), p_in_em_drive_w: t('pInV'), p_delivered_w: t('pDel'),
      p_mech_loss_w: t('pMech'), p_coil_loss_w: t('pCoil'), displacement_peak_m: t('disp'),
      load_voltage_rms_v: Math.sqrt(t('pDel') * d.rl), p_diode_loss_w: 0, p_inversion_loss_w: 0,
      balance_error: Math.abs(pin - t('pDel') - t('pMech') - t('pCoil')) / Math.max(Math.abs(t('pInF')) + Math.abs(t('pInV')), 1e-300) });
  }

  /* ======================= Piezo cantilever (Erturk & Inman single mode) ======================= */
  const EPS0 = 8.8541878128e-12;
  const psRel = (epsT, d31, Y) => (epsT * EPS0 - d31 * d31 * Y) / EPS0;
  const PZT_NOTE = "Fatigue tests on PZT bimorph beams saw resonance drift, capacitance loss and micro-cracks in the tensile layer at 620-730 microstrain peak tensile strain (Pillatsch et al., Smart Mater. Struct. 2017, doi:10.1088/1361-665X/aa5a5d; other PZT grades). Observed degradation, not a guaranteed limit.", MFC_NOTE = "Reliability tests on MFC harvesters propose ~600 microstrain as the reliable upper limit; cracks initiate above ~1000 microstrain (as summarised in arXiv:2209.00252).";
  // Reported temperature data as ratios to 25 °C; generated from raecn/materials.py (see test).
  const LIBRARY = {"vibration":{"Car engine compartment":{"a":12.0,"f":200.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"Base of a 3-axis machine tool":{"a":10.0,"f":70.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"Blender casing":{"a":6.4,"f":121.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"Clothes dryer":{"a":3.5,"f":121.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"Person tapping their heel":{"a":3.0,"f":1.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":"1 Hz is far below most harvesters"},"Car instrument panel":{"a":3.0,"f":13.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"Door frame just after the door closes":{"a":3.0,"f":125.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":"a short burst, not continuous"},"Small microwave oven":{"a":2.5,"f":121.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"HVAC vent in an office (strong)":{"a":1.5,"f":60.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":"reported range 0.2-1.5 m/s²"},"HVAC vent in an office (weak)":{"a":0.2,"f":60.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":"reported range 0.2-1.5 m/s²"},"Window next to a busy road":{"a":0.7,"f":100.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"CD drive in a notebook computer":{"a":0.6,"f":75.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"Second-story floor of a busy office":{"a":0.2,"f":100.0,"src":"Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 (magnitude of the fundamental vibration mode)","note":""},"Car hood above the engine":{"a":9.81,"f":44.0,"src":"Measured with MEMS accelerometers: about 44 Hz, 0.5-2.5 g (Sensors 23 (2023), PMC10223881)","note":"1 g used, middle of the reported 0.5-2.5 g"}},"chips":{"LTC3588-1, 3.3 V out":{"on":5.05,"off":3.67,"iq":0.95,"eta":0.8,"vd":0.2,"src":"Analog Devices LTC3588-1 datasheet (Rev C): UVLO, 950 nA quiescent in regulation, UVLO 5.05 V rising / 3.67 V falling, bridge loss 400 mV typ at 10 µA","note":"built-in bridge; efficiency is an assumption (datasheet gives curves, not one number)","price":3.89},"LTC3588-1, 1.8 V out":{"on":4.04,"off":2.87,"iq":0.95,"eta":0.8,"vd":0.2,"src":"Analog Devices LTC3588-1 datasheet (Rev C): UVLO, 950 nA quiescent in regulation, UVLO 4.04 V rising / 2.87 V falling, bridge loss 400 mV typ at 10 µA","note":"built-in bridge; efficiency is an assumption","price":3.89},"LTC3588-2, 5 V out":{"on":16.0,"off":14.0,"iq":1.5,"eta":0.8,"vd":0.2,"src":"Analog Devices LTC3588-2: UVLO 16 V rising / 14 V falling, 1500 nA quiescent in regulation","note":"for high-voltage piezos; efficiency is an assumption","price":4.48},"bq25570 (example thresholds)":{"on":3.3,"off":2.8,"iq":0.488,"eta":0.8,"vd":0.3,"src":"Texas Instruments bq25570 datasheet: 488 nA quiescent, buck efficiency up to 93 %, thresholds set by resistors","note":"needs an external bridge (Schottky assumed); thresholds are example settings; 0.8 efficiency assumed at microwatt levels","price":null}},"parts":{"Mide PPA-1011, light tip mass (60 Hz)":{"layout":"unimorph","L":53.9,"b":20.8,"hp":0.15,"hs":0.56,"tip":2.4,"zeta":0.00358,"drag":0.10682,"f":60.0,"R":17300.0,"src":"Mide / Piezo.com PPA Products datasheet & user manual (2016): construction, capacitance, resonance vs tip mass, and RMS power at 0.25-2 g","note":"single PZT-5H layer on FR4; matches the datasheet rows within about 13 %"},"Mide PPA-1011, heavy tip mass (21 Hz)":{"layout":"unimorph","L":53.9,"b":20.8,"hp":0.15,"hs":0.56,"tip":23.7,"zeta":0.01481,"drag":0.84755,"f":21.0,"R":33700.0,"src":"Mide / Piezo.com PPA Products datasheet & user manual (2016): construction, capacitance, resonance vs tip mass, and RMS power at 0.25-2 g","note":"single PZT-5H layer on FR4; matches the datasheet rows within about 15 %"},"Mide PPA-2011, heavy tip mass (24 Hz)":{"layout":"bimorph_parallel","L":53.9,"b":20.8,"hp":0.15,"hs":0.46,"tip":33.4,"zeta":1e-05,"drag":1.56394,"f":24.0,"R":30900.0,"src":"Mide / Piezo.com PPA Products datasheet & user manual (2016): construction, capacitance, resonance vs tip mass, and RMS power at 0.25-2 g","note":"two PZT-5H layers on FR4; matches the datasheet rows within about 20 %; the model needs 33 g where the datasheet used 25 g to reach 24 Hz"}},"storage":{"Supercapacitor 0.1 F, 5.5 V (Abracon ADCV-S05R5SA104X)":{"kind":"supercap","v_max":5.5,"capacitance_f":0.1,"leak_ua":3.0,"capacity_uah":0.0,"v_nominal":0.0,"self_discharge_pct_year":0.0,"volume_cm3":1.28,"source":"Abracon ADCV-S05R5S datasheet (5.5 V coin supercapacitors): maximum leakage measured after 72 h at 5.5 V, 25 °C (IEC 62391-1)","note":"11.5 mm × 12.3 mm"},"Supercapacitor 0.47 F, 5.5 V (Abracon ADCV-S05R5SA474Q)":{"kind":"supercap","v_max":5.5,"capacitance_f":0.47,"leak_ua":6.0,"capacity_uah":0.0,"v_nominal":0.0,"self_discharge_pct_year":0.0,"volume_cm3":1.28,"source":"Abracon ADCV-S05R5S datasheet (5.5 V coin supercapacitors): maximum leakage measured after 72 h at 5.5 V, 25 °C (IEC 62391-1)","note":"11.5 mm × 12.3 mm"},"Supercapacitor 1 F, 5.5 V (Abracon ADCV-S05R5SA105R)":{"kind":"supercap","v_max":5.5,"capacitance_f":1.0,"leak_ua":8.0,"capacity_uah":0.0,"v_nominal":0.0,"self_discharge_pct_year":0.0,"volume_cm3":5.55,"source":"Abracon ADCV-S05R5S datasheet (5.5 V coin supercapacitors): maximum leakage measured after 72 h at 5.5 V, 25 °C (IEC 62391-1)","note":"18.7 mm × 20.2 mm"},"Thin-film battery 12 µAh, 3.8 V (Cymbet EnerChip CBC012)":{"kind":"battery","v_max":4.1,"capacitance_f":0.0,"leak_ua":0.0,"capacity_uah":12.0,"v_nominal":3.8,"self_discharge_pct_year":4.0,"volume_cm3":null,"source":"Cymbet EnerChip datasheets (DS-72-01, DS-72-02): self-discharge 5-year average at 25 °C, 2.5 %/year non-recoverable + 1.5 %/year recoverable; charge from 4.1 V","note":"solid state, surface mount; first month loses about 4 % (recoverable)"},"Thin-film battery 50 µAh, 3.8 V (Cymbet EnerChip CBC050)":{"kind":"battery","v_max":4.1,"capacitance_f":0.0,"leak_ua":0.0,"capacity_uah":50.0,"v_nominal":3.8,"self_discharge_pct_year":4.0,"volume_cm3":null,"source":"Cymbet EnerChip datasheets (DS-72-01, DS-72-02): self-discharge 5-year average at 25 °C, 2.5 %/year non-recoverable + 1.5 %/year recoverable; charge from 4.1 V","note":"discontinued, not for new designs; first month loses about 5 % (recoverable)"},"Rechargeable coin cell 65 mAh, 3 V (ML2032)":{"kind":"battery","v_max":3.0,"capacitance_f":0.0,"leak_ua":0.0,"capacity_uah":65000.0,"v_nominal":3.0,"self_discharge_pct_year":2.0,"volume_cm3":1.0,"source":"Maxell/Panasonic ML2032 datasheets: 65 mAh nominal at 3 V; charge at 3.0-3.3 V; self-discharge no more than 2 %/year at 20 °C","note":"20 mm × 3.2 mm, the size of a CR2032"}},"teg":{"Marlow TG12-4 (30 × 34 mm)":{"t_mean_c":[27.0,80.0,110.0,140.0],"seebeck_v_k":[0.05466666666666666,0.05466666666666666,0.05416666666666667,0.0525],"r_ohm":[3.085,4.409180327868852,4.982311320754717,5.512499999999999],"theta_k_w":[2.37,2.37,2.31,2.21],"max_hot_c":200.0,"size":"30 × 34 × 3.3 mm","source":"Marlow (Coherent) TG12-4 datasheet: cold side 50 °C, hot side 110/170/230 °C give Voc 3.28/6.50/9.45 V, optimum power 0.61/2.12/4.05 W, thermal resistance 2.37/2.31/2.21 °C/W; AC resistance 2.76-3.41 Ω at 27 °C. R here is the effective resistance Voc²/(4·P), so the optimum powers are reproduced exactly."}}};
  const TEMP_DATA = {"PZT-5A":{"T":[0.0,20.0,40.0,60.0,80.0,100.0,120.0,140.0,160.0,180.0,200.0],"d":[0.846109839817,0.971967963387,1.08409610984,1.182494279176,1.267734553776,1.338672768879,1.396453089245,1.440503432494,1.470823798627,1.487986270023,1.491418764302],"e":[0.927681082856,0.98445107586,1.04664677242,1.114382397875,1.187543726887,1.266187872125,1.350314833588,1.439924611277,1.535017205192,1.635592615332,1.741650841698],"y":[1.006201995806,1.000938107509,0.997196198541,0.994942734615,0.994170456805,0.994853318783,0.997016572098,1.000666666667,1.005836291772,1.01257897591,1.020950539533],"conf":"reported"},"PZT-5H":{"T":[-100.0,-90.0,-80.0,-70.0,-60.0,-50.0,-40.0,-30.0,-20.0,-10.0,0.0,10.0,20.0,25.0,30.0,40.0,50.0,60.0,70.0,80.0],"d":[0.564391635322,0.599240304496,0.634088973671,0.668937642845,0.703786312019,0.738634981193,0.773483650368,0.808332319542,0.843180988716,0.87802965789,0.912878327064,0.947726996239,0.982575665413,1.0,1.017424334587,1.052273003761,1.087121672936,1.12197034211,1.156819011284,1.191667680458],"e":[0.652762383275,0.583077906075,0.552611628758,0.553038548573,0.576860066537,0.617403987434,0.668824519815,0.726102275999,0.785044272073,0.842283927889,0.89528106707,0.942321917004,0.982519108846,1.0,1.015811677522,1.04296506172,1.065571103901,1.086048050289,1.107640550879,1.134419659431],"y":[1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0],"conf":"reported"},"PZT-5H (E&I bimorph)":{"T":[-100.0,-90.0,-80.0,-70.0,-60.0,-50.0,-40.0,-30.0,-20.0,-10.0,0.0,10.0,20.0,25.0,30.0,40.0,50.0,60.0,70.0,80.0],"d":[0.564391635322,0.599240304496,0.634088973671,0.668937642845,0.703786312019,0.738634981193,0.773483650368,0.808332319542,0.843180988716,0.87802965789,0.912878327064,0.947726996239,0.982575665413,1.0,1.017424334587,1.052273003761,1.087121672936,1.12197034211,1.156819011284,1.191667680458],"e":[0.652762383275,0.583077906075,0.552611628758,0.553038548573,0.576860066537,0.617403987434,0.668824519815,0.726102275999,0.785044272073,0.842283927889,0.89528106707,0.942321917004,0.982519108846,1.0,1.015811677522,1.04296506172,1.065571103901,1.086048050289,1.107640550879,1.134419659431],"y":[1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0],"conf":"reported"},"PZT-5H (Mide PPA)":{"T":[-100.0,-90.0,-80.0,-70.0,-60.0,-50.0,-40.0,-30.0,-20.0,-10.0,0.0,10.0,20.0,25.0,30.0,40.0,50.0,60.0,70.0,80.0],"d":[0.564391635322,0.599240304496,0.634088973671,0.668937642845,0.703786312019,0.738634981193,0.773483650368,0.808332319542,0.843180988716,0.87802965789,0.912878327064,0.947726996239,0.982575665413,1.0,1.017424334587,1.052273003761,1.087121672936,1.12197034211,1.156819011284,1.191667680458],"e":[0.652762383275,0.583077906075,0.552611628758,0.553038548573,0.576860066537,0.617403987434,0.668824519815,0.726102275999,0.785044272073,0.842283927889,0.89528106707,0.942321917004,0.982519108846,1.0,1.015811677522,1.04296506172,1.065571103901,1.086048050289,1.107640550879,1.134419659431],"y":[1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0,1.0],"conf":"reported"},"MFC P2 (approx.)":{"T":[0.0,20.0,40.0,60.0,80.0,85.0],"d":[0.846109839817,0.971967963387,1.08409610984,1.182494279176,1.267734553776,1.285469107551],"e":[0.927681082856,0.98445107586,1.04664677242,1.114382397875,1.187543726887,1.207204763197],"y":[1.006201995806,1.000938107509,0.997196198541,0.994942734615,0.994170456805,0.994341084401],"conf":"approximate"}};
  const PVDF_T_NOTE = "PVDF's sensitivity rises with temperature, but reports disagree: ~0.5 %/\u00b0C for typical sensors versus ~2-3 %/\u00b0C measured on an aluminium substrate at 0-45 \u00b0C (Faust & Lakes, Ferroelectrics 481 (2015) 1). Its stiffness also falls. RAECN has no trustworthy curve, so PVDF is simulated at room-temperature values. Enter your own coefficients if you have film data.";
  const MATERIALS = {
    'PZT-5A': {Y: 66e9, rho: 7800, d31: -190e-12, eps: 1500, conf: 'validated', src: 'Erturk & Inman, Smart Mater. Struct. 18 (2009) 025009, Table 1', tmax: 350, tkind: 'Curie', strainUe: 620, strainNote: PZT_NOTE, temp: TEMP_DATA['PZT-5A']},
    'PZT-5H': {Y: 62e9, rho: 7800, d31: -320e-12, eps: psRel(3800, -320e-12, 62e9), conf: 'datasheet', src: 'Piezo Systems PSI-5H4E datasheet', tmax: 250, tkind: 'Curie', strainUe: 620, strainNote: PZT_NOTE, temp: TEMP_DATA['PZT-5H']},
    'PZT-5H (Mide PPA)': {Y: 62e9, rho: 7800, d31: -320e-12, eps: 0.48 * psRel(3800, -320e-12, 62e9), conf: 'approximate', src: 'PZT-5H as in Mide/Piezo.com PPA harvesters, permittivity scaled x0.48 to match datasheet capacitance', tmax: 250, tkind: 'Curie', strainUe: 620, strainNote: PZT_NOTE, temp: TEMP_DATA['PZT-5H (Mide PPA)']},
    'PZT-5H (E&I bimorph)': {Y: 60.6e9, rho: 7500, d31: -16.6 / 60.6e9, eps: 2886, conf: 'validated', src: 'Erturk & Inman, Piezoelectric Energy Harvesting (Wiley 2011), PZT-5H bimorph without tip mass', tmax: 250, tkind: 'Curie', strainUe: 620, strainNote: PZT_NOTE, temp: TEMP_DATA['PZT-5H (E&I bimorph)']},
    'PVDF film': {Y: 3e9, rho: 1780, d31: 23e-12, eps: psRel(12, 23e-12, 3e9), conf: 'datasheet', src: 'Measurement Specialties / TE DT-series datasheet; Micromachines 15 (2024) 274', tmax: 80, tkind: 'operating', tmin: -40},
    'MFC P2 (approx.)': {Y: 30.3e9, rho: 5440, d31: -210e-12, eps: 1700, conf: 'approximate', src: 'Heliyon 10 (2024) e34776; Sensors 25 (2025) 3071 (sources disagree)', tmax: 85, tkind: 'operating', tmin: -35, strainUe: 600, strainNote: MFC_NOTE, temp: TEMP_DATA['MFC P2 (approx.)']},
  };
  const SUBSTRATES = {Brass: {Y: 105e9, rho: 9000, tcY: -4.8e-4}, Aluminium: {Y: 70e9, rho: 2700, tcY: -5.3e-4}, Steel: {Y: 200e9, rho: 7850, tcY: -2.3e-4}, FR4: {Y: 24e9, rho: 1850, tcY: 0}};
  const interp = (x, xs, ys) => { if (x <= xs[0]) return ys[0]; const n = xs.length - 1; if (x >= xs[n]) return ys[n]; let i = 0; while (xs[i + 1] < x) i++; return ys[i] + (ys[i + 1] - ys[i]) * (x - xs[i]) / (xs[i + 1] - xs[i]); };
  const epsT = m => m.eps + m.d31 * m.d31 * m.Y / EPS0;
  function materialAt(m, T) {
    if (!m.temp || T === 25) return m;
    const t = m.temp, fd = interp(T, t.T, t.d), fe = interp(T, t.T, t.e), fy = interp(T, t.T, t.y), d31 = m.d31 * fd, Y = m.Y * fy;
    return {...m, d31, Y, eps: psRel(epsT(m) * fe, d31, Y)};
  }
  const useT = s => s.use_temperature_data !== false;
  const substrateAt = (s, sb) => (!sb || !useT(s) || !sb.tcY || s.temperature_c === 25) ? sb : {...sb, Y: sb.Y * (1 + sb.tcY * (s.temperature_c - 25))};
  const isPiezo = s => s.transducer === 'piezo';
  const tf = (s, pct) => 1 + (pct || 0) / 100 * (s.temperature_c - 25);
  function effMaterial(s) {
    const m0 = MATERIALS[s.piezo_material]; if (!m0) throw new Error('Unknown piezo material');
    const m = useT(s) ? materialAt(m0, s.temperature_c) : m0;
    const fd = (s.piezo_d31_scale ?? 1) * tf(s, s.tc_d31_pct_per_c), fy = (s.piezo_youngs_scale ?? 1) * tf(s, s.tc_youngs_pct_per_c), fe = (s.piezo_eps_scale ?? 1) * tf(s, s.tc_eps_pct_per_c);
    if (Math.min(fd, fy, fe) <= 0) throw new Error('Material scale/temperature factors must stay positive');
    return {...m, d31: m.d31 * fd, Y: m.Y * fy, eps: m.eps * fe};
  }

  function beamOf(s, over = {}) {
    const g = {L: s.beam_length_mm / 1000, b: s.beam_width_mm / 1000, hp: s.piezo_thickness_mm / 1000,
      hs: s.substrate_thickness_mm / 1000, Mt: s.tip_mass_g / 1000, layout: s.piezo_layout,
      zeta: s.piezo_damping_ratio, pz: effMaterial(s), sb: substrateAt(s, SUBSTRATES[s.substrate_material]), ...over};
    if (!g.sb) throw new Error('Unknown substrate');
    return g;
  }
  function section(g) {
    const {b, hp, hs, pz, sb} = g;
    let layers = g.layout === 'unimorph' ? [[0, hs, sb.Y, sb.rho], [hs, hs + hp, pz.Y, pz.rho]]
      : [[0, hp, pz.Y, pz.rho], [hp, hp + hs, sb.Y, sb.rho], [hp + hs, 2 * hp + hs, pz.Y, pz.rho]];
    layers = layers.filter(l => l[1] > l[0]);
    const ea = layers.reduce((a, l) => a + l[2] * (l[1] - l[0]), 0);
    const zn = layers.reduce((a, l) => a + l[2] * (l[1] - l[0]) * (l[0] + l[1]) / 2, 0) / ea;
    const EI = b * layers.reduce((a, l) => { const h = l[1] - l[0], d = (l[0] + l[1]) / 2 - zn; return a + l[2] * (h ** 3 / 12 + h * d * d); }, 0);
    const m = b * layers.reduce((a, l) => a + l[3] * (l[1] - l[0]), 0);
    const top = layers[layers.length - 1];
    return {EI, m, hpc: Math.abs((top[0] + top[1]) / 2 - zn), cOuter: Math.abs(top[1] - zn)};
  }
  function mode(g) {
    const {L} = g, sec = section(g), mu = g.Mt / (sec.m * L);
    const ch = l => 1 + Math.cos(l) * Math.cosh(l) + l * mu * (Math.cos(l) * Math.sinh(l) - Math.sin(l) * Math.cosh(l));
    let lo = 1e-6, hi = 1.88;
    for (let i = 0; i < 200; i++) { const mid = (lo + hi) / 2; if (ch(lo) * ch(mid) <= 0) hi = mid; else lo = mid; }
    const lam = (lo + hi) / 2, w = lam * lam / (L * L) * Math.sqrt(sec.EI / sec.m);
    const sig = (Math.sin(lam) - Math.sinh(lam) + lam * mu * (Math.cos(lam) - Math.cosh(lam))) / (Math.cos(lam) + Math.cosh(lam) - lam * mu * (Math.sin(lam) - Math.sinh(lam)));
    const phi = x => { const q = lam * x / L; return Math.cos(q) - Math.cosh(q) + sig * (Math.sin(q) - Math.sinh(q)); };
    const N = 2000, hx = L / N; let i1 = 0, i2 = 0;
    for (let k = 0; k <= N; k++) { const wgt = k === 0 || k === N ? 1 : (k % 2 ? 4 : 2), f = phi(k * hx); i1 += wgt * f; i2 += wgt * f * f; }
    i1 *= hx / 3; i2 *= hx / 3;
    const pL = phi(L), dpL = lam / L * (-Math.sin(lam) - Math.sinh(lam) + sig * (Math.cos(lam) - Math.cosh(lam)));
    const A = 1 / Math.sqrt(sec.m * i2 + g.Mt * pL * pL);
    return {w, phiL: A * pL, dphiL: A * dpL, gamma: sec.m * A * i1 + g.Mt * A * pL, sec, strainPerTip: 2 * (lam / L) ** 2 * sec.cOuter / Math.abs(pL)};
  }
  const naturalOf = g => mode(g).w / TAU;
  // Frequency only (same eigenvalue as mode(), no mode-shape integrals): used for tuning.
  function freqOf(g) {
    const {L} = g, sec = section(g), mu = g.Mt / (sec.m * L);
    const ch = l => 1 + Math.cos(l) * Math.cosh(l) + l * mu * (Math.cos(l) * Math.sinh(l) - Math.sin(l) * Math.cosh(l));
    let lo = 1e-6, hi = 1.88;
    for (let i = 0; i < 200; i++) { const mid = (lo + hi) / 2; if (ch(lo) * ch(mid) <= 0) hi = mid; else lo = mid; }
    const lam = (lo + hi) / 2; return lam * lam / (L * L) * Math.sqrt(sec.EI / sec.m) / TAU;
  }
  // First n bending modes, signed and mass-normalised (mirrors PiezoCantilever.modes).
  function modes(g, n) {
    const {L} = g, sec = section(g), mu = g.Mt / (sec.m * L);
    const ch = l => 1 / Math.cosh(l) + Math.cos(l) + l * mu * (Math.cos(l) * Math.tanh(l) - Math.sin(l));
    const M = 4000 * (n + 2), top = (n + 1.5) * Math.PI, roots = [];
    let xa = 1e-6, fa = ch(xa);
    for (let k = 1; k < M && roots.length < n; k++) {
      const xb = 1e-6 + (top - 1e-6) * k / (M - 1), fb = ch(xb);
      if (fa * fb < 0) { let lo = xa, hi = xb; for (let i = 0; i < 100; i++) { const m = (lo + hi) / 2; if (ch(lo) * ch(m) <= 0) hi = m; else lo = m; } roots.push((lo + hi) / 2); }
      xa = xb; fa = fb;
    }
    if (roots.length < n) throw new Error('Mode search failed');
    return roots.map(lam => {
      const sig = (Math.sin(lam) - Math.sinh(lam) + lam * mu * (Math.cos(lam) - Math.cosh(lam))) / (Math.cos(lam) + Math.cosh(lam) - lam * mu * (Math.sin(lam) - Math.sinh(lam)));
      const phi = x => { const q = lam * x / L; return Math.cos(q) - Math.cosh(q) + sig * (Math.sin(q) - Math.sinh(q)); };
      const N = 4000, hx = L / N; let i1 = 0, i2 = 0;
      for (let k = 0; k <= N; k++) { const wgt = k === 0 || k === N ? 1 : (k % 2 ? 4 : 2), f = phi(k * hx); i1 += wgt * f; i2 += wgt * f * f; }
      i1 *= hx / 3; i2 *= hx / 3;
      const pL = phi(L), dpL = lam / L * (-Math.sin(lam) - Math.sinh(lam) + sig * (Math.cos(lam) - Math.cosh(lam))), A = 1 / Math.sqrt(sec.m * i2 + g.Mt * pL * pL);
      return {lam, w: lam * lam / (L * L) * Math.sqrt(sec.EI / sec.m), phiL: A * pL, dphiL: A * dpL, gamma: sec.m * A * i1 + g.Mt * A * pL, curv0: -2 * A * (lam / L) ** 2, sec};
    });
  }
  let memoMM = {key: null, val: null};
  function multimodeDevice(s, n) {
    const key = KEYS_GEOM.map(k => s[k]).join('|') + '|' + n;
    if (memoMM.key !== key) {
      const g = beamOf(s), md = modes(g, n), e31 = g.pz.d31 * g.pz.Y, eps = g.pz.eps * EPS0, sec = md[0].sec;
      const [kt, kc] = g.layout === 'bimorph_parallel' ? [2, 2] : g.layout === 'unimorph' ? [1, 1] : [1, 0.5];
      memoMM = {key, val: {w: md.map(d => d.w), zeta: g.zeta, th: md.map(d => kt * e31 * g.b * sec.hpc * d.dphiL), gam: md.map(d => d.gamma), phiL: md.map(d => d.phiL),
        cp: kc * eps * g.b * g.L / g.hp, strain: md.map(d => d.curv0 * sec.cOuter)}};
    }
    return memoMM.val;
  }
  // complex helpers [re, im]
  const cMul = (a, b) => [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]], cDiv = (a, b) => { const d = b[0] * b[0] + b[1] * b[1]; return [(a[0] * b[0] + a[1] * b[1]) / d, (a[1] * b[0] - a[0] * b[1]) / d]; };
  function multimodeSteady(d, R, f, A) {
    const w = TAU * f, n = d.w.length, den = d.w.map(wr => [wr * wr - w * w, 2 * d.zeta * wr * w]);
    let num = [0, 0], ye = [1 / R, w * d.cp];
    for (let r = 0; r < n; r++) {
      const F = -d.gam[r] * A, q = cDiv([0, w * d.th[r]], den[r]);
      num = [num[0] + q[0] * F, num[1] + q[1] * F]; ye = [ye[0] + q[0] * d.th[r], ye[1] + q[1] * d.th[r]];
    }
    const v = cDiv(num, ye); let tip = [0, 0], st = [0, 0], pIn = 0, pMech = 0;
    for (let r = 0; r < n; r++) {
      const F = -d.gam[r] * A, eta = cDiv([F - d.th[r] * v[0], -d.th[r] * v[1]], den[r]), deta = cMul([0, w], eta), m2 = deta[0] ** 2 + deta[1] ** 2;
      tip = [tip[0] + d.phiL[r] * eta[0], tip[1] + d.phiL[r] * eta[1]]; st = [st[0] + d.strain[r] * eta[0], st[1] + d.strain[r] * eta[1]];
      pIn += 0.5 * F * deta[0]; pMech += d.zeta * d.w[r] * m2;
    }
    const vAmp = Math.hypot(v[0], v[1]);
    return {vAmp, disp: Math.hypot(tip[0], tip[1]), strain: Math.hypot(st[0], st[1]), pIn, pMech, pDel: 0.5 * vAmp * vAmp / R};
  }
  const KEYS_GEOM = ['piezo_material', 'substrate_material', 'piezo_layout', 'beam_length_mm', 'beam_width_mm', 'piezo_thickness_mm', 'substrate_thickness_mm', 'tip_mass_g', 'piezo_damping_ratio', 'piezo_d31_scale', 'piezo_youngs_scale', 'piezo_eps_scale', 'tc_d31_pct_per_c', 'tc_youngs_pct_per_c', 'tc_eps_pct_per_c', 'temperature_c', 'use_temperature_data'];
  let memo = {key: null, val: null};
  function piezoDevice(s) {
    const key = KEYS_GEOM.map(k => s[k]).join('|');
    if (memo.key !== key) memo = {key, val: piezoCore(s)};
    return {...memo.val, R: s.load_resistance_ohm};
  }
  function piezoCore(s) {
    const g = beamOf(s), md = mode(g), e31 = g.pz.d31 * g.pz.Y, eps = g.pz.eps * EPS0;
    const th1 = e31 * g.b * md.sec.hpc * md.dphiL, cp1 = eps * g.b * g.L / g.hp;
    const [th, cp] = g.layout === 'bimorph_parallel' ? [2 * th1, 2 * cp1] : g.layout === 'unimorph' ? [th1, cp1] : [th1, cp1 / 2];
    const theta = Math.abs(th), w = md.w;
    return {w, zeta: g.zeta, theta, cp, gamma: Math.abs(md.gamma), phiL: Math.abs(md.phiL), R: s.load_resistance_ohm,
      fn: w / TAU, foc: Math.sqrt(w * w + theta * theta / cp) / TAU, k2: (theta * theta / cp) / (w * w + theta * theta / cp),
      beamMass: md.sec.m * g.L, conf: g.pz.conf, src: g.pz.src, strainPerTip: md.strainPerTip};
  }
  function piezoSteady(d, f, A, R = d.R) {
    const w = TAU * f, ye = c(1 / R, w * d.cp), F = -d.gamma * A;
    const den = add(c(d.w * d.w - w * w, 2 * d.zeta * d.w * w), div(c(0, w * d.theta * d.theta), ye));
    const eta = div(c(F), den), deta = mul(c(0, w), eta), v = div(mul(c(d.theta), deta), ye);
    return {disp: d.phiL * Math.sqrt(abs2(eta)), vAmp: Math.sqrt(abs2(v)), pMech: 0.5 * 2 * d.zeta * d.w * abs2(deta),
      pDel: 0.5 * abs2(v) / R, pIn: 0.5 * F * deta.re};
  }
  function piezoOptimalLoad(d, f) {
    const P = lr => piezoSteady(d, f, 1, Math.pow(10, lr)).pDel, gr = (Math.sqrt(5) - 1) / 2;
    let a = 0, b = 9, x1 = b - gr * (b - a), x2 = a + gr * (b - a), f1 = P(x1), f2 = P(x2);
    for (let i = 0; i < 90; i++) { if (f1 < f2) { a = x1; x1 = x2; f1 = f2; x2 = a + gr * (b - a); f2 = P(x2); } else { b = x2; x2 = x1; f2 = f1; x1 = b - gr * (b - a); f1 = P(x1); } }
    return Math.pow(10, (a + b) / 2);
  }
  function piezoPhasor(s) {
    if (s.vibration_shape !== 'sine') throw new Error('Sweeps need a steady-hum vibration');
    const n = Math.round(s.piezo_modes || 1);
    if (n < 1 || n > 4) throw new Error('piezo_modes must be 1 to 4');
    const r = n > 1 ? multimodeSteady(multimodeDevice(s, n), s.load_resistance_ohm, s.vibration_freq_hz, s.vibration_accel_m_s2)
      : piezoSteady(piezoDevice(s), s.vibration_freq_hz, s.vibration_accel_m_s2);
    return finish({_strain: n > 1 ? r.strain * 1e6 : undefined,p_in_vibration_w: r.pIn, p_in_em_drive_w: 0, p_delivered_w: r.pDel, p_mech_loss_w: r.pMech, p_coil_loss_w: 0,
      displacement_peak_m: r.disp, load_voltage_rms_v: r.vAmp / Math.SQRT2,
      balance_error: Math.abs(r.pIn - r.pDel - r.pMech) / Math.max(Math.abs(r.pIn), 1e-300)});
  }

  /* ======================= Sources: random vibration and recordings ======================= */
  function mulberry32(seed) {
    let a = seed >>> 0;
    return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }
  function fft(re, im, inverse) {
    const n = re.length;
    for (let i = 1, j = 0; i < n; i++) { let bit = n >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit; if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; } }
    for (let len = 2; len <= n; len <<= 1) {
      const ang = (inverse ? 2 : -2) * Math.PI / len, wr = Math.cos(ang), wi = Math.sin(ang);
      for (let i = 0; i < n; i += len) {
        let cr = 1, ci = 0;
        for (let k = 0; k < len / 2; k++) {
          const a = i + k, b = a + len / 2, xr = re[b] * cr - im[b] * ci, xi = re[b] * ci + im[b] * cr;
          re[b] = re[a] - xr; im[b] = im[a] - xi; re[a] += xr; im[a] += xi;
          const nr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = nr;
        }
      }
    }
  }
  function randomSamples(psd, lo, hi, dur, seed = 1, oversample = 25) {
    if (!(lo > 0 && hi > lo) || psd < 0 || dur <= 0) throw new Error('Random vibration needs 0 < low < high band, PSD ≥ 0, duration > 0');
    const fs = oversample * hi, n = 1 << Math.ceil(Math.log2(Math.max(dur * fs, 16))), df = fs / n;
    const re = new Float64Array(n), im = new Float64Array(n), rnd = mulberry32(seed), amp = Math.sqrt(2 * psd * df) * n / 2;
    for (let k = 1; k < n / 2; k++) { const f = k * df; if (f >= lo && f <= hi) { const ph = TAU * rnd(); re[k] = amp * Math.cos(ph); im[k] = amp * Math.sin(ph); re[n - k] = re[k]; im[n - k] = -im[k]; } }
    fft(re, im, true);
    for (let i = 0; i < n; i++) re[i] /= n;
    return { t0: 0, fs, a: re, maxFreq: hi, duration: dur };
  }
  function fromSamples(t, a) {
    const n = t.length; if (n < 2) throw new Error('Need at least two samples');
    for (let i = 1; i < n; i++) if (!(t[i] > t[i - 1])) throw new Error('Time must be strictly increasing');
    const dts = []; for (let i = 1; i < n; i++) dts.push(t[i] - t[i - 1]); dts.sort((x, y) => x - y);
    const dt = dts[Math.floor(dts.length / 2)];
    return { t0: t[0], fs: 1 / dt, a: Float64Array.from(a), tArr: Float64Array.from(t), maxFreq: 0.5 / dt, duration: t[n - 1] - t[0] };
  }
  function sampler(src) {
    const a = src.a, last = a.length - 1, t0 = src.t0;
    if (!src.tArr) { const inv = src.fs; return t => { const x = (t - t0) * inv; if (x < 0 || x > last) return 0; const k = Math.min(Math.floor(x), last - 1), f = x - k; return a[k] + (a[k + 1] - a[k]) * f; }; }
    const T = src.tArr; let k = 0;
    return t => { if (t < T[0] || t > T[last]) return 0; if (t < T[k]) k = 0; while (k < last - 1 && T[k + 1] < t) k++; const f = (t - T[k]) / (T[k + 1] - T[k]); return a[k] + (a[k + 1] - a[k]) * f; };
  }
  function parseCSV(text, unit = 'm/s^2', fsOpt = 0) {
    const rows = [];
    for (const line of text.split(/\r?\n/)) {
      const parts = line.trim().split(/[,;\t ]+/).filter(Boolean); if (!parts.length) continue;
      const nums = parts.map(Number);
      if (nums.some(x => !isFinite(x))) { if (rows.length) throw new Error('Non-numeric data line: ' + line.slice(0, 60)); continue; }
      rows.push(nums);
    }
    if (rows.length < 2) throw new Error('Need at least two numeric rows');
    const w = Math.min(...rows.map(r => r.length));
    let t, a;
    if (w === 1) { if (!fsOpt) throw new Error('One column of data: give the sample rate'); a = rows.map(r => r[0]); t = a.map((_, i) => i / fsOpt); }
    else { t = rows.map(r => r[0] - rows[0][0]); a = rows.map(r => r[1]); }
    if (unit === 'g') a = a.map(x => x * G0); else if (unit !== 'm/s^2') throw new Error("Unit must be 'm/s^2' or 'g'");
    return fromSamples(t, a);
  }

  /* ======================= Unified engine ======================= */
  function plantOf(s) {
    const bist = s.bistable_well_mm > 0, beta = bist ? 1 / (s.bistable_well_mm * 1e-3) ** 2 : (s.duffing_beta_per_mm2 || 0) * 1e6, ls = bist ? -1 : 1;
    if (isPiezo(s)) { const d = piezoDevice(s); return { kind: 'piezo', M: 1, C: 2 * d.zeta * d.w, K: d.w * d.w, G: d.gamma, tip: d.phiL, beta, ls, drag: s.air_drag_ns2_m2 || 0, theta: d.theta, cp: d.cp, fn: d.fn, foc: d.foc }; }
    if (s.output_circuit === 'sshi') throw new Error('SSHI applies to piezo harvesters only');
    const d = device(s);
    return { kind: 'em', M: d.m, C: d.cm, K: d.k, G: d.m, tip: 1, beta, ls, drag: s.air_drag_ns2_m2 || 0, bl: d.bl, rc: d.rc, L: d.L, fn: naturalFreq(s) };
  }
  const circuitOf = s => ({ kind: s.output_circuit || 'resistor', RL: s.load_resistance_ohm, Vd: s.diode_drop_v ?? 0.3,
    Cs: (s.storage_capacitance_uf ?? 10) * 1e-6, Vs0: s.storage_initial_v ?? 0, Rdc: (s.charging_only || s.pm_enabled) ? 0 : s.load_resistance_ohm, gam: s.inversion_quality ?? 0.7,
    pmP: s.pm_enabled ? s.pm_load_power_uw * 1e-6 : 0, pmOn: s.pm_on_v, pmOff: s.pm_off_v, pmEta: s.pm_efficiency, pmIq: s.pm_enabled ? s.pm_quiescent_ua * 1e-6 : 0 });

  function engineRun(p, ci, dur, accel, drive, o = {}) {
    const rect = ci.kind !== 'resistor', em = p.kind === 'em';
    if (em && rect && !(p.rc > 0)) throw new Error('Rectifier mode needs coil resistance > 0');
    if (!em && !(p.cp > 0)) throw new Error('Piezo needs Cp > 0');
    const maxSteps = o.maxSteps ?? 1.5e6, fhi = o.fhi;
    let dt = 1 / (fhi * (o.spc ?? (!em && rect ? 400 : 100))), useXe = false, tauE = Infinity;
    if (em && !rect && p.L > 0) { tauE = p.L / (p.rc + ci.RL); useXe = tauE > dt / 20; }
    if (!em && !rect) { tauE = ci.RL * p.cp; useXe = tauE > dt / 20; }
    if (!em && rect) useXe = true;
    if (useXe && isFinite(tauE)) dt = Math.min(dt, 0.5 * tauE);
    if (dur / dt > maxSteps) { dt = dur / maxSteps; if (useXe && isFinite(tauE) && dt > 0.5 * tauE) useXe = false; }
    const n = Math.max(1, Math.ceil(dur / dt)); dt = dur / n;
    const invDc = ci.Rdc > 0 ? 1 / ci.Rdc : 0, vce = 2 * ci.Vd, rt = (p.rc || 0) + ci.RL, pb = p.beta * p.tip * p.tip;
    const pm = rect && ci.pmP > 0;
    if (pm && !(ci.pmOff > 0 && ci.pmOff < ci.pmOn && ci.pmEta > 0 && ci.pmEta <= 1)) throw new Error('Power manager needs 0 < off voltage < on voltage and 0 < efficiency ≤ 100%');
    let pmOnState = pm && (o.init && o.init.vs != null ? o.init.vs : ci.Vs0) >= ci.pmOn;
    const pmI = vs => { let i = vs > 0 ? (ci.pmIq || 0) : 0; if (pmOnState && vs > 0) i += ci.pmP / (ci.pmEta * vs); return i; };
    const out = new Float64Array(10);
    function elec(t, y) {
      const dq = y[1];
      if (em) {
        const emf = p.bl * dq;
        if (!rect) { const vd = drive ? drive(t) : 0; const i = useXe ? y[2] : (emf + vd) / rt; out[0] = p.bl * i; out[1] = i; out[2] = vd; out[3] = useXe ? (emf + vd - rt * i) / p.L : 0; out[4] = 0; out[5] = vd * i; out[6] = p.rc * i * i; out[7] = 0; out[8] = 0; out[9] = ci.RL * i * i; return out; }
        const vs = y[3], over = Math.abs(emf) - vs - vce, ia = over > 0 ? over / p.rc : 0, i = emf >= 0 ? ia : -ia;
        out[0] = p.bl * i; out[1] = i; out[2] = 0; out[3] = 0; out[4] = (ia - vs * invDc - (rect ? pmI(vs) : 0)) / ci.Cs; out[5] = 0; out[6] = p.rc * i * i; out[7] = vce * ia; out[8] = vs * vs * invDc; out[9] = 0; return out;
      }
      const src = p.theta * dq;
      if (!rect) { const v = useXe ? y[2] : ci.RL * src; out[0] = p.theta * v; out[1] = v / ci.RL; out[2] = 0; out[3] = useXe ? (src - v / ci.RL) / p.cp : 0; out[4] = 0; out[5] = 0; out[6] = 0; out[7] = 0; out[8] = 0; out[9] = v * v / ci.RL; return out; }
      const v = y[2], vs = y[3], sg = v >= 0 ? 1 : -1, ipm = pmI(vs);
      out[0] = p.theta * v; out[2] = 0; out[5] = 0; out[6] = 0; out[9] = 0; out[8] = vs * vs * invDc;
      if (Math.abs(v) >= (vs + vce) * (1 - 1e-12) - 1e-15 && src * sg > 0) { /* tolerance: rounding must not flip the clamp */ const as = Math.abs(src), dvs = (as - vs * invDc - ipm) / (p.cp + ci.Cs), ir = as - p.cp * dvs; out[1] = sg * ir; out[3] = sg * dvs; out[4] = dvs; out[7] = vce * ir; }
      else { out[1] = 0; out[3] = src / p.cp; out[4] = -(vs * invDc + ipm) / ci.Cs; out[7] = 0; }
      return out;
    }
    function deriv(t, y) {
      const F = -p.G * accel(t), e = elec(t, y), q = y[0], dq = y[1];
      const vsN = y[3], on = pmOnState && vsN > 0;
      const fdr = (p.drag || 0) * p.tip ** 3 * Math.abs(dq) * dq;
      return [dq, (F - p.C * dq - fdr - p.K * q * ((p.ls ?? 1) + pb * q * q) - e[0]) / p.M, e[3], e[4], F * dq, e[5], p.C * dq * dq + fdr * dq, e[6], e[7], e[8], e[9],
        on ? ci.pmP : 0, on ? ci.pmP * (1 / ci.pmEta - 1) : 0, (rect && vsN > 0) ? (ci.pmIq || 0) * vsN : 0];
    }
    const vLoad = (t, y) => { const e = elec(t, y); return rect ? y[3] : em ? ci.RL * e[1] : (useXe ? y[2] : ci.RL * p.theta * y[1]); };
    const vTerm = (t, y) => { const e = elec(t, y); if (em) return rect ? p.bl * y[1] - p.rc * e[1] : ci.RL * e[1]; return useXe ? y[2] : ci.RL * p.theta * y[1]; };
    const stored = (t, y) => { const e = elec(t, y); let E = 0.5 * p.M * y[1] * y[1] + ((p.ls ?? 1) < 0 && pb > 0 ? 0.25 * p.K * pb * (y[0] * y[0] - 1 / pb) ** 2 : 0.5 * p.K * y[0] * y[0] + 0.25 * p.K * pb * y[0] ** 4);
      if (em && useXe) E += 0.5 * p.L * y[2] * y[2]; if (!em && useXe) E += 0.5 * p.cp * y[2] * y[2]; return E; };
    const rk4 = (t, y, h) => {
      const k1 = deriv(t, y), y2 = y.map((q, j) => q + 0.5 * h * k1[j]), k2 = deriv(t + 0.5 * h, y2);
      const y3 = y.map((q, j) => q + 0.5 * h * k2[j]), k3 = deriv(t + 0.5 * h, y3), y4 = y.map((q, j) => q + h * k3[j]), k4 = deriv(t + h, y4);
      return y.map((q, j) => q + h / 6 * (k1[j] + 2 * k2[j] + 2 * k3[j] + k4[j]));
    };
    // diode state: piezo clamp conducting, or EM emf above the storage + diode drops
    const mode = y => em ? (Math.abs(p.bl * y[1]) > y[3] + vce ? 1 : 0) : (Math.abs(y[2]) >= (y[3] + vce) * (1 - 1e-12) - 1e-15 && p.theta * y[1] * (y[2] >= 0 ? 1 : -1) > 0 ? 1 : 0);
    function clampPiezo(y) {   // a fixed step can overshoot the diode clamp: pass the excess charge on, as the diodes would
      if (em || !rect) return;
      const av = Math.abs(y[2]), vc = y[3] + vce;
      if (av > vc) {
        const sg = y[2] >= 0 ? 1 : -1, vsN = (p.cp * (av - vce) + ci.Cs * y[3]) / (p.cp + ci.Cs);
        const before = 0.5 * p.cp * y[2] * y[2] + 0.5 * ci.Cs * y[3] * y[3];
        y[2] = sg * (vsN + vce);
        const after = 0.5 * p.cp * y[2] * y[2] + 0.5 * ci.Cs * vsN * vsN;
        y[3] = vsN; y[8] += before - after;      // book the conduction loss so the ledger stays exact
      }
    }
    let y = [0, 0, 0, rect ? ci.Vs0 : 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
    if (o.init) { y[0] = o.init.q || 0; y[1] = o.init.dq || 0; if (useXe) y[2] = o.init.xe || 0; if (rect && o.init.vs != null) y[3] = o.init.vs; }
    const vs0 = y[3], E0 = stored(0, y), mf = o.measureFrom ?? 0, target = o.chargeTarget ?? Infinity;
    const keep = Math.max(1, Math.floor(n / (o.traceN ?? 4000)));
    const T = [], Z = [], AB = [], VL = [], VD = [], VS = [], VT = [], DEV = [], LED = [];
    let hops = 0, lastSg = 0, inv = 0, invN = 0, maxRes = 0, maxScale = 1e-300, mark = null, pk = 0, sq = 0, cnt = 0, tCharge = NaN, firstOn = pmOnState ? 0 : NaN, turnOns = 0, onTime = 0;
    const cum = (y, t) => { const gain = rect ? 0.5 * ci.Cs * (y[3] * y[3] - vs0 * vs0) : 0; return { vib: y[4], drv: y[5], mech: y[6], coil: y[7], diode: y[8], inv, conv: y[12] + y[13], dev: y[11], del: y[9] + y[10] + gain + y[11], E: stored(t, y) }; };
    for (let k = 0; k <= n; k++) {
      const t = k * dt, C = cum(y, t);
      const res = C.vib + C.drv - (C.E - E0) - C.mech - C.coil - C.diode - C.inv - C.conv - C.del;
      maxRes = Math.max(maxRes, Math.abs(res)); maxScale = Math.max(maxScale, Math.abs(C.vib + C.drv), C.E, C.mech + C.coil + C.diode + C.inv + C.conv);
      if (mark === null && t >= mf - 1e-15) mark = { t, C };
      if (t >= mf - 1e-15) { const sg = Math.sign(y[0]); if (sg !== 0) { if (lastSg !== 0 && sg !== lastSg) hops++; lastSg = sg; } pk = Math.max(pk, Math.abs(p.tip * y[0])); const vl = vLoad(t, y); sq += vl * vl; cnt++; }
      if (rect && isNaN(tCharge) && y[3] >= target) tCharge = t;
      if (k % keep === 0 || k === n) { T.push(t); Z.push(p.tip * y[0]); AB.push(accel(t)); VL.push(vLoad(t, y)); VD.push(drive ? drive(t) : 0); VS.push(y[3]); VT.push(vTerm(t, y)); DEV.push(pmOnState ? 1 : 0); LED.push([C.vib, C.drv, C.E, C.mech, C.coil, C.del, C.diode, C.inv, C.conv]); }
      if (k === n) break;
      const dqOld = y[1], y0s = y.slice(), m0 = rect ? mode(y) : 0;
      y = rk4(t, y, dt);
      if (rect && mode(y) !== m0) {   // a diode switched inside this step: redo it in 16 sub-steps
        y = y0s; const h = dt / 128;
        for (let j = 0; j < 128; j++) { y = rk4(t + j * h, y, h); clampPiezo(y); }
      }
      clampPiezo(y);
      if (pmOnState) onTime += dt;
      if (pm) { if (!pmOnState && y[3] >= ci.pmOn) { pmOnState = true; turnOns++; if (isNaN(firstOn)) firstOn = t + dt; } else if (pmOnState && y[3] <= ci.pmOff) pmOnState = false; }
      if (ci.kind === 'sshi' && k > 0 && dqOld !== 0 && Math.sign(dqOld) !== Math.sign(y[1])) {
        const vOld = y[2]; y[2] = -ci.gam * vOld; inv += 0.5 * p.cp * vOld * vOld * (1 - ci.gam * ci.gam); invN++;
      }
    }
    const F = cum(y, dur), span = dur - mark.t, rate = key => span > 0 ? (F[key] - mark.C[key]) / span : NaN;
    return { n, dt, dur, useXe, final: { q: y[0], dq: y[1], xe: useXe ? y[2] : 0, vs: y[3] }, F, rate, pk, rms: Math.sqrt(sq / Math.max(cnt, 1)),
      tCharge, inversions: invN, hops, balance: maxRes / maxScale, pm: { firstOn, turnOns, onTime }, trace: { T, Z, AB, VL, VD, VS, VT, DEV, LED } };
  }

  /* ======================= Scenario-level runs (mirror of scenarios.simulate) ======================= */
  const phasorApplies = s => s.vibration_shape === 'sine' && (s.output_circuit || 'resistor') === 'resistor' && !(s.duffing_beta_per_mm2) && !(s.bistable_well_mm > 0) && !(s.air_drag_ns2_m2 > 0);
  const tauOf = (s, p) => { let C = p.C; if (p.kind === 'em' && (s.output_circuit || 'resistor') === 'resistor') C += p.bl * p.bl / (p.rc + s.load_resistance_ohm); return 2 * p.M / C; };
  function simulate(s, o = {}) {
    const p = plantOf(s), ci = circuitOf(s), tau = tauOf(s, p), maxSettle = o.maxSettle ?? 3;
    const freqs = [naturalFreq(s)]; if (p.kind === 'piezo') freqs.push(p.foc); if (s.bistable_well_mm > 0) freqs.push(Math.SQRT2 * naturalFreq(s));
    let settle = Math.min(10 * tau, maxSettle);
    const pmOn = !!s.pm_enabled && ci.kind !== 'resistor';
    if (ci.kind !== 'resistor' && !s.charging_only && !pmOn) settle = Math.min(Math.max(settle, 5 * s.load_resistance_ohm * ci.Cs), maxSettle);
    let accel, drive = null, dur, mf; const shape = s.vibration_shape;
    if (shape === 'sine') {
      const A = s.vibration_accel_m_s2, w = TAU * s.vibration_freq_hz; accel = t => A * Math.sin(w * t); freqs.push(s.vibration_freq_hz);
      if (s.em_drive_voltage_v && p.kind === 'em' && ci.kind === 'resistor') { const V = s.em_drive_voltage_v, wd = TAU * driveFreq(s); drive = t => V * Math.sin(wd * t); freqs.push(driveFreq(s)); }
      if (pmOn) { dur = s.sim_duration_s || 5; mf = 0; }
      else if (s.charging_only) { dur = s.sim_duration_s || 2; mf = 0; }
      else {
        let measure = 50 / Math.min(...freqs);
        const beat = drive ? Math.abs(s.vibration_freq_hz - driveFreq(s)) : 0;
        if (beat > 1e-9) { measure = Math.min(Math.max(measure, 10 / beat), 5); measure = Math.max(1, Math.round(measure * beat)) / beat; }
        dur = settle + measure; mf = settle;
      }
    } else if (shape === 'shock') {
      const A = s.vibration_accel_m_s2, wd = s.shock_width_ms / 1000; accel = t => t >= 0 && t <= wd ? A * Math.sin(Math.PI * t / wd) : 0;
      freqs.push(1.5 / wd); dur = wd + Math.min(10 * tau, maxSettle); mf = 0;
    } else if (shape === 'random') {
      const src = randomSamples(s.random_psd, s.random_f_lo_hz, s.random_f_hi_hz, s.random_duration_s, s.random_seed);
      accel = sampler(src); freqs.push(s.random_f_hi_hz); dur = s.random_duration_s; mf = Math.min(3 * tau, 0.3 * dur);
    } else if (shape === 'recording') {
      if (!o.recording) throw new Error('Load a recording first');
      accel = sampler(o.recording); freqs.push(o.recording.maxFreq); dur = o.recording.duration; mf = 0;
    } else throw new Error('Unknown vibration type');
    if (s.sim_duration_s && (shape === 'sine' || shape === 'shock') && !(s.charging_only || pmOn)) { dur = s.sim_duration_s; mf = Math.min(mf, 0.5 * dur); }
    const R = engineRun(p, ci, dur, accel, drive, { fhi: Math.max(...freqs), measureFrom: mf, chargeTarget: s.charge_target_v ?? 3.3, maxSteps: o.maxSteps, spc: o.spc, init: s.bistable_well_mm > 0 ? { q: s.bistable_well_mm * 1e-3 / p.tip } : undefined });
    const r = { p_in_vibration_w: R.rate('vib'), p_in_em_drive_w: R.rate('drv'), p_delivered_w: R.rate('del'), p_mech_loss_w: R.rate('mech'),
      p_coil_loss_w: R.rate('coil'), p_diode_loss_w: R.rate('diode'), p_inversion_loss_w: R.rate('inv'), displacement_peak_m: R.pk, load_voltage_rms_v: R.rms,
      energy_in_j: R.F.vib + R.F.drv, energy_delivered_j: R.F.del, energy_lost_j: R.F.mech + R.F.coil + R.F.diode + R.F.inv, energy_stored_j: R.F.E,
      balance_error: R.balance, inversions: R.inversions, settled: shape !== 'sine' || !!s.charging_only || pmOn || settle >= 10 * tau - 1e-12,
      inductance_ignored: p.kind === 'em' && p.L > 0 && ci.kind === 'resistor' && !R.useXe, capacitance_ignored: p.kind === 'piezo' && ci.kind === 'resistor' && !R.useXe };
    if (ci.kind !== 'resistor') {
      r.storage_v_final = R.final.vs; r.charge_time_s = R.tCharge;
      if (isNaN(R.tCharge) && r.p_delivered_w > 0 && s.charging_only) r.charge_time_estimate_s = dur + 0.5 * ci.Cs * (s.charge_target_v ** 2 - R.final.vs ** 2) / r.p_delivered_w;
    }
    if (s.bistable_well_mm > 0) r.well_hops = R.hops;
    if (pmOn) { r.device_energy_j = R.F.dev; r.p_device_w = R.F.dev / dur; r.device_on_fraction = R.pm.onTime / dur; r.device_first_on_s = R.pm.firstOn; r.device_turn_ons = R.pm.turnOns; r.p_converter_loss_w = R.rate('conv'); }
    if (shape === 'sine' && !(s.charging_only || pmOn)) finish(r); else r.efficiency = r.energy_in_j > 0 ? r.energy_delivered_j / r.energy_in_j : 0;
    Object.assign(r, fom(s, r), strainMetrics(s, r)); Object.assign(r, sizeBattery(s, r));
    return { metrics: r, trace: R.trace, settle, dur, dt: R.dt };
  }
  // Energizer CR2032: 235 mAh to 2.0 V at 3.0 V nominal; 1.0 cm3. Tip block assumed tungsten.
  const CR2032_J = 0.235 * 3600 * 3.0, TIP_RHO = 19.3;
  function sizeBattery(s, r) {
    const pUse = s.pm_enabled && r.p_device_w != null ? r.p_device_w : r.p_delivered_w;
    const out = {moving_mass_g: NaN, envelope_cm3: NaN, power_density_uw_cm3: NaN, days_per_coin_cell: NaN, useful_power_w: pUse};
    if (isPiezo(s)) {
      const layers = s.piezo_layout.startsWith('bimorph') ? 2 : 1, g = beamOf(s), area = s.beam_length_mm * s.beam_width_mm / 100;
      const tcm = (layers * s.piezo_thickness_mm + s.substrate_thickness_mm) / 10;
      out.moving_mass_g = area * (layers * s.piezo_thickness_mm * g.pz.rho + s.substrate_thickness_mm * g.sb.rho) / 10 / 1000 + s.tip_mass_g;
      const env = area * (tcm + 2 * (r.displacement_peak_m || 0) * 100) + s.tip_mass_g / TIP_RHO;
      out.envelope_cm3 = env; if (isFinite(pUse) && env > 0) out.power_density_uw_cm3 = pUse * 1e6 / env;
    } else out.moving_mass_g = s.mass_g;
    if (isFinite(pUse) && pUse > 0) out.days_per_coin_cell = CR2032_J / pUse / 86400;
    return out;
  }
  // Reverse design (mirrors raecn/design.py): smallest piezo beam meeting a power target.
  const DESIGN_RANGES = {beam_length_mm: [5, 80], beam_width_mm: [2, 40], piezo_thickness_mm: [0.1, 0.5], substrate_thickness_mm: [0.05, 0.5]};
  function designScore(s, why) {
    const no = k => { if (why) why[k] = (why[k] || 0) + 1; return null; };
    try {
      s = tuned(s); s = {...s, load_resistance_ohm: matchedLoad(s)};
      const r = phasor(s), m = MATERIALS[s.piezo_material];
      if (m.strainUe && r.piezo_strain_peak_ue > m.strainUe) return no('would bend past the crack-risk strain');
      if (s.tip_mass_g > 200) return no('needs a tip mass over 200 g');
      return {scenario: s, power_w: r.p_delivered_w, envelope_cm3: r.envelope_cm3, strain_ue: r.piezo_strain_peak_ue, moving_mass_g: r.moving_mass_g};
    } catch (e) { return no('cannot be tuned to the frequency'); }
  }
  function reverseDesign(target, accel, freq, o = {}) {
    if (!(target > 0 && accel > 0 && freq > 0)) throw new Error('target power, vibration and frequency must be > 0');
    const base = {...(o.base || {}), transducer: 'piezo', vibration_shape: 'sine', output_circuit: 'resistor', vibration_accel_m_s2: accel, vibration_freq_hz: freq,
      tip_mass_g: 0, pm_enabled: false, charging_only: false, duffing_beta_per_mm2: 0, bistable_well_mm: 0, air_drag_ns2_m2: 0, piezo_modes: 1};
    const rnd = mulberry32(o.seed ?? 0), found = [], n = o.samples ?? 60, keep = o.keep ?? 3, why = {};
    for (const mat of o.materials || ['PZT-5A', 'PZT-5H']) for (const lay of o.layouts || ['bimorph_series', 'unimorph']) for (let i = 0; i < n; i++) {
      const geo = {}; for (const [k, [lo, hi]] of Object.entries(DESIGN_RANGES)) geo[k] = Math.exp(Math.log(lo) + rnd() * (Math.log(hi) - Math.log(lo)));
      const d = designScore({...base, piezo_material: mat, piezo_layout: lay, ...geo}, why); if (d && d.power_w >= target) found.push(d); else if (d) why['too little power'] = (why['too little power'] || 0) + 1;
    }
    found.sort((a, b) => a.envelope_cm3 - b.envelope_cm3);
    const narrow = d => {
      const s = d.scenario, lo = DESIGN_RANGES.beam_width_mm[0], at = b => designScore({...s, beam_width_mm: b, tip_mass_g: 0}), gap = b => { const x = at(b); return (x ? x.power_w : 0) - target; };
      if (gap(lo) >= 0) return at(lo);
      let a = lo, b = s.beam_width_mm; if (gap(b) < 0) return null;
      for (let i = 0; i < 40 && b - a > 1e-3; i++) { const m = (a + b) / 2; if (gap(m) >= 0) b = m; else a = m; }
      const x = at(b * 1.001); return x && x.power_w >= target * 0.999 ? x : null;
    };
    let out = found.slice(0, 4 * keep).map(d => narrow(d) || d).sort((a, b) => a.envelope_cm3 - b.envelope_cm3);
    if (o.maxEnvelope != null) out = out.filter(d => d.envelope_cm3 <= o.maxEnvelope);
    out = out.slice(0, keep); out.rejected = why; return out;
  }
  function strainMetrics(s, r) { if (r._strain !== undefined) { const u = r._strain; delete r._strain; return { piezo_strain_peak_ue: u }; } return { piezo_strain_peak_ue: isPiezo(s) && isFinite(r.displacement_peak_m) ? piezoDevice(s).strainPerTip * r.displacement_peak_m * 1e6 : NaN }; }
  // Longest published clean endurance test (Pillatsch et al. 2017): 20 M cycles at 620 µε.
  function lifetimeNote(s, r) {
    const m = isPiezo(s) ? MATERIALS[s.piezo_material] : null, ue = r.piezo_strain_peak_ue;
    if (!m || !m.strainUe || m.strainNote !== PZT_NOTE || !isFinite(ue)) return null;
    const f = s.vibration_shape === 'sine' ? s.vibration_freq_hz : naturalFreq(s), days = 20e6 / (f * 86400), g3 = x => +x.toPrecision(3), fq = +f.toPrecision(4);
    const span = days < 1 ? `${g3(days * 24)} hours` : days < 365 ? `${g3(days)} days` : `${g3(days / 365)} years`;
    if (ue <= m.strainUe) return `Lifetime: at ${Math.round(ue)} µε this beam is inside the published endurance tests (no damage after 20 million cycles at 620 µε, Pillatsch et al. 2017). At ${fq} Hz that covers only ${span} of running; longer life at lower strain is likely but unproven, so plan an endurance test before relying on it for years.`;
    return `Lifetime: at ${Math.round(ue)} µε this beam is beyond the published clean tests. In those tests damage came within about a million cycles (a crack at about 0.7 million in a shaker test; a beam at 730 µε ended its test at 1.2 million; Pillatsch et al. 2017). A million cycles is about ${g3(1e6 / (f * 3600))} hours at ${fq} Hz.`;
  }
  function strokeCheck(s, r) {
    const d = r.displacement_peak_m;
    if (!(s.max_stroke_mm > 0) || !isFinite(d)) return [];
    const mm = d * 1e3, g3 = x => +x.toPrecision(3);
    if (mm > s.max_stroke_mm) return [`Peak motion is ±${g3(mm)} mm but there is only ±${s.max_stroke_mm} mm of room: the mass will hit its end stops. Real output will be lower than shown, with impacts and wear. Reduce the vibration level or Q, or add room.`];
    if (mm >= 0.8 * s.max_stroke_mm) return [`Peak motion is ±${g3(mm)} mm, close to the ±${s.max_stroke_mm} mm of room.`];
    return [];
  }
  function strainCheck(s, r) { return strainOnly(s, r).concat(strokeCheck(s, r)); }
  function strainOnly(s, r) {
    if (!isPiezo(s)) return [];
    const ue = r.piezo_strain_peak_ue, m = MATERIALS[s.piezo_material];
    if (!isFinite(ue) || m.strainUe == null) return [];
    if (ue >= m.strainUe) return [`Peak strain at the beam root is about ${Math.round(ue)} microstrain, at or above the ~${m.strainUe} microstrain where trouble is reported for ${s.piezo_material}. ${m.strainNote} Expect a shortened life: reduce the vibration level, add a stopper, or use a longer or thinner beam.`];
    if (ue >= 0.75 * m.strainUe) return [`Peak strain at the beam root is about ${Math.round(ue)} microstrain, approaching the ~${m.strainUe} microstrain where trouble is reported for ${s.piezo_material}.`];
    return [];
  }
  function fom(s, r) {
    const o = { power_per_g2_w: NaN, npd_w_per_g2_cm3: NaN, device_volume_cm3: NaN };
    if (s.vibration_shape !== 'sine' || !(s.vibration_accel_m_s2 > 0)) return o;
    const ag = s.vibration_accel_m_s2 / G0; o.power_per_g2_w = r.p_delivered_w / (ag * ag);
    if (isPiezo(s)) { const layers = s.piezo_layout.startsWith('bimorph') ? 2 : 1; const vol = s.beam_length_mm * s.beam_width_mm * (layers * s.piezo_thickness_mm + s.substrate_thickness_mm) / 1000; o.device_volume_cm3 = vol; o.npd_w_per_g2_cm3 = o.power_per_g2_w / vol; }
    return o;
  }
  function phasor(s) {
    if (s.vibration_shape !== 'sine') throw new Error('Needs a steady-hum vibration');
    if (!phasorApplies(s)) throw new Error('Needs a resistive load and a linear spring');
    const r = isPiezo(s) ? piezoPhasor(s) : emPhasor(s); Object.assign(r, fom(s, r), strainMetrics(s, r)); return Object.assign(r, sizeBattery(s, r));
  }
  const evaluate = (s, o) => phasorApplies(s) ? phasor(s) : simulate(s, o).metrics;

  function stepSweep(s, freqs, onStep) {
    const p = plantOf(s), ci = circuitOf(s), tau = tauOf(s, p), rows = []; let state = null;
    for (const f of freqs) {
      const nSet = Math.min(600, Math.max(20, Math.ceil(6 * tau * f))), dur = (nSet + 10) / f, A = s.vibration_accel_m_s2, w = TAU * f;
      const R = engineRun(p, ci, dur, t => A * Math.sin(w * t), null, { fhi: Math.max(f, naturalFreq(s)), measureFrom: dur - 10 / f, init: state, traceN: 10 });
      state = R.final; rows.push({ f, disp: R.pk, p: R.rate('del') }); if (onStep) onStep(rows.length);
    }
    return rows;
  }

  /* ======================= Design helpers, warnings, tolerance, budget ======================= */
  const naturalFreq = s => isPiezo(s) ? naturalOf(beamOf(s)) : s.resonant_freq_hz * Math.sqrt(tfS(s, s.tc_stiffness_pct_per_c));
  function solve(fn, lo, hi) { for (let i = 0; i < 200; i++) { const m = (lo + hi) / 2; if (fn(lo) * fn(m) <= 0) hi = m; else lo = m; } return (lo + hi) / 2; }
  function tuned(s) {
    if (!isPiezo(s)) return { ...s, resonant_freq_hz: s.vibration_freq_hz / Math.sqrt(tfS(s, s.tc_stiffness_pct_per_c)) };
    const target = s.vibration_freq_hz, fm = mt => freqOf(beamOf(s, { Mt: mt })) - target;
    if (fm(0) >= 0) { let hi = Math.max(s.tip_mass_g / 1000, 1e-4); while (fm(hi) > 0 && hi < 1e3) hi *= 2; if (hi < 1e3) return { ...s, tip_mass_g: +(solve(fm, 0, hi) * 1000).toPrecision(5) }; }
    const fl = len => freqOf(beamOf(s, { Mt: 0, L: len })) - target;
    if (fl(1e-4) < 0 || fl(2) > 0) throw new Error('No beam length between 0.1 mm and 2 m reaches that frequency');
    return { ...s, tip_mass_g: 0, beam_length_mm: +(solve(fl, 1e-4, 2) * 1000).toPrecision(5) };
  }
  function matchedLoad(s) {
    if (!isPiezo(s)) return optimalLoad(s);
    const d = piezoDevice(s), oc = s.output_circuit || 'resistor';
    if (oc === 'resistor') return piezoOptimalLoad(d, s.vibration_freq_hz);
    const g = oc === 'rectifier' ? -1 : s.inversion_quality;
    return Math.PI / (TAU * s.vibration_freq_hz * d.cp * (1 - g));
  }
  function openCircuitVoltage(s) {
    if (isPiezo(s)) return piezoSteady(piezoDevice(s), s.vibration_freq_hz, s.vibration_accel_m_s2, 1e12).vAmp;
    const d = { ...device(s), L: 0, rl: 1e12 }; d.rt = d.rc + d.rl;
    return d.bl * steady(d, s.vibration_freq_hz, -d.m * s.vibration_accel_m_s2, 0).vel;
  }
  function temperatureNotes(s) {
    const T = s.temperature_c;
    if (T === 25) return [];
    if (!isPiezo(s)) {
      if (s.use_temperature_data === false) return ['Reported temperature data is switched off, so the coil and magnet keep their 25 °C values (plus any coefficients you entered).'];
      const [fbl, fr] = emTemp(T), pc = x => `${x >= 0 ? '+' : ''}${Math.round(100 * x)}%`;
      const out = [`At ${T} °C the coil resistance is ${pc(fr - 1)} and the magnet coupling (Bl) ${pc(fbl - 1)} versus 25 °C. ` + EM_T_SRC];
      if (T > NDFEB_MAX) out.push(`${T} °C is above the ${NDFEB_MAX} °C rating of standard N-grade NdFeB magnets: they can lose strength permanently. High-temperature grades (H, SH, UH) are rated to 120-180 °C.`);
      return out;
    }
    const m = MATERIALS[s.piezo_material], name = s.piezo_material;
    if (!useT(s)) return ['Reported temperature data is switched off, so the materials keep their 25 °C values (plus any coefficients you entered).'];
    const t = m.temp;
    if (!t) return [name === 'PVDF film' ? PVDF_T_NOTE : `No reported temperature data for ${name}; 25 °C values are used.`];
    const lo = t.T[0], hi = t.T[t.T.length - 1];
    if (T < lo || T > hi) return [`${T} °C is outside the reported data for ${name} (${lo} to ${hi} °C), so its ${T > hi ? hi : lo} °C values are used. Treat results as rough.`];
    const e = materialAt(m, T), pct = x => `${x >= 0 ? '+' : ''}${Math.round(100 * x)}%`;
    return [`At ${T} °C, ${name}'s d31 is ${pct(e.d31 / m.d31 - 1)} and its permittivity ${pct(epsT(e) / epsT(m) - 1)} versus 25 °C (reported data${t.conf === 'reported' ? '' : ', approximate'}).`];
  }
  function warnings(s) {
    const out = [], T = s.temperature_c;
    if (!isPiezo(s)) out.push(...temperatureNotes(s));
    if (isPiezo(s)) {
      const m = MATERIALS[s.piezo_material];
      out.push(...temperatureNotes(s));
      if ((s.piezo_modes || 1) > 1 && !phasorApplies(s)) out.push('Higher bending modes are only included for a steady sine into a resistor. This run uses the first mode only.');
      if (m.conf === 'approximate') out.push(`${s.piezo_material} values are approximate. Check them against the supplier datasheet before trusting the numbers.`);
      if (m.tmax != null) {
        if (m.tkind === 'Curie') { if (T >= 0.5 * m.tmax) out.push(`${T} °C is at or above half of ${s.piezo_material}'s Curie temperature (${m.tmax} °C). As a rule of thumb, performance drifts and depoling risk grows above that.`); }
        else if (T >= m.tmax) out.push(`${T} °C exceeds ${s.piezo_material}'s maximum operating temperature (${m.tmax} °C).`);
        else if (T >= m.tmax - 25) out.push(`${T} °C is within 25 °C of ${s.piezo_material}'s maximum operating temperature (${m.tmax} °C). Expect drift.`);
      }
      if (m.tmin != null && T < m.tmin) out.push(`${T} °C is below ${s.piezo_material}'s minimum operating temperature (${m.tmin} °C).`);
      if (s.em_drive_voltage_v) out.push("The coil drive doesn't apply to a piezo harvester and is ignored.");
    }
    if ((s.output_circuit || 'resistor') !== 'resistor' && s.vibration_shape === 'sine') {
      const voc = openCircuitVoltage(s);
      if (voc < 2 * s.diode_drop_v) out.push(`The harvester's open-circuit voltage (~${voc.toPrecision(3)} V peak) is below the two diode drops (${(2 * s.diode_drop_v).toPrecision(3)} V), so almost nothing gets through the rectifier.`);
      else if (s.pm_enabled && voc - 2 * s.diode_drop_v < s.pm_on_v) out.push(`The storage can charge to at most about ${(voc - 2 * s.diode_drop_v).toPrecision(3)} V (open-circuit ${voc.toPrecision(3)} V minus the bridge), below the ${s.pm_on_v} V the regulator needs to start, so the device will never switch on. Use a chip with a lower start voltage, more vibration, or a better-tuned harvester.`);
    }
    if (s.bistable_well_mm > 0) out.push(`Bistable: the device rests in one of two wells at ±${s.bistable_well_mm} mm (small motion there runs at ${(Math.SQRT2 * naturalFreq(s)).toPrecision(4)} Hz). Strong enough shaking makes it snap between wells, which can be chaotic, so results depend on the start and on run length.` + (s.duffing_beta_per_mm2 ? ' The spring nonlinearity setting is replaced by the two-well spring.' : ''));
    else if (s.duffing_beta_per_mm2) out.push('Nonlinear spring: the result depends on how the frequency was reached. Run an up/down sweep to see the jumps.');
    return out;
  }
  const DEFAULT_TOL = { electromagnetic: { resonant_freq_hz: 0.01, quality_factor: 0.2, coupling_bl: 0.1, coil_resistance_ohm: 0.05, mass_g: 0.02 },
    piezo: { piezo_d31_scale: 0.1, piezo_youngs_scale: 0.05, piezo_thickness_mm: 0.05, beam_length_mm: 0.01, tip_mass_g: 0.02, piezo_damping_ratio: 0.2 } };
  function tolerance(s, n = 300, seed = 1, spreads = null, needW = null) {
    spreads = spreads || DEFAULT_TOL[s.transducer]; const rnd = mulberry32(seed), P = [], F = [];
    const normal = () => { const u = Math.max(rnd(), 1e-12), v = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * v); };
    if (!phasorApplies(s)) n = Math.min(n, 30);
    for (let i = 0; i < n; i++) { const si = { ...s }; for (const [k, sd] of Object.entries(spreads)) si[k] = s[k] * (1 + sd * Math.max(-3, Math.min(3, normal()))); try { P.push(evaluate(si).p_delivered_w); F.push(naturalFreq(si)); } catch (e) { /* skip invalid draw */ } }
    const q = (a, x) => { const b = [...a].sort((u, v) => u - v); const i = (b.length - 1) * x, lo = Math.floor(i); return b[lo] + (b[Math.min(lo + 1, b.length - 1)] - b[lo]) * (i - lo); };
    return { p10: q(P, 0.1), p50: q(P, 0.5), p90: q(P, 0.9), nominal: evaluate(s).p_delivered_w, f10: q(F, 0.1), f90: q(F, 0.9), samples: P, n: P.length, spreads, yield: needW ? P.filter(p => p >= needW).length / P.length : null };
  }
  function budget(availW, needW = 0, eventJ = 0, intervalS = 0, conv = 1) {
    const usable = Math.max(availW, 0) * conv, eventW = intervalS > 0 ? eventJ / intervalS : 0, need = needW + eventW, spare = usable - needW;
    return { usable, need, supported: usable >= need && need > 0, margin: need > 0 ? usable / need : Infinity, fastest: spare > 0 && eventJ > 0 ? eventJ / spare : Infinity };
  }

  /* ======================= Resonant coil link (Tesla / LC) ======================= */
  function linkTuned(f0, L1, L2, Q1, Q2, k, RL) { const w = TAU * f0; return { L1, C1: 1 / (w * w * L1), R1: w * L1 / Q1, L2, C2: 1 / (w * w * L2), R2: w * L2 / Q2, k, RL, f0 }; }
  function linkInfo(l) { const w = TAU * l.f0, q1 = w * l.L1 / l.R1, q2 = w * l.L2 / l.R2, u = l.k * l.k * q1 * q2;
    return { fom: u, etaMax: u / (1 + Math.sqrt(1 + u)) ** 2, Ropt: l.R2 * Math.sqrt(1 + u), kCrit: 1 / Math.sqrt(q1 * w * l.L2 / (l.R2 + l.RL)) }; }
  function linkSteady(l, f, V = 1) {
    const w = TAU * f, M = l.k * Math.sqrt(l.L1 * l.L2);
    const z1 = c(l.R1, w * l.L1 - 1 / (w * l.C1)), z2 = c(l.R2 + l.RL, w * l.L2 - 1 / (w * l.C2)), zm = c(0, w * M);
    const i1 = div(mul(c(V), z2), sub(mul(z1, z2), mul(zm, zm))), i2 = div(mul(c(-1), mul(zm, i1)), z2);
    const pin = 0.5 * V * i1.re, pl = 0.5 * l.RL * abs2(i2);
    return { pin, pLoad: pl, pTx: 0.5 * l.R1 * abs2(i1), pRx: 0.5 * l.R2 * abs2(i2), eff: pin > 0 ? pl / pin : 0, vLoad: l.RL * Math.sqrt(abs2(i2)), gain: V ? l.RL * Math.sqrt(abs2(i2)) / V : 0 };
  }

  /* ======================= Harvester arrays ======================= */
  function arraySpread(n, fc, spread, Mtot, Q, bl, rc, rl, cfrac = 0) {
    const m = Mtot / n, el = [];
    for (let i = 0; i < n; i++) { const f = n === 1 ? fc : fc * (1 + spread * (i / (n - 1) - 0.5)), k = m * (TAU * f) ** 2; el.push({ m, k, c: Math.sqrt(k * m) / Q, f }); }
    const kmean = el.reduce((a, e) => a + e.k, 0) / n;
    return { el, kc: cfrac * kmean, bl, rc, rl };
  }
  function arraySteady(arr, f, A) {
    const n = arr.el.length, w = TAU * f, ce = arr.bl * arr.bl / (arr.rc + arr.rl);
    const Mx = []; const b = [];
    for (let i = 0; i < n; i++) { const row = []; for (let j = 0; j < n; j++) row.push(c(0)); Mx.push(row); b.push(c(-arr.el[i].m * A)); }
    for (let i = 0; i < n; i++) { const e = arr.el[i]; let kd = e.k; if (i > 0) kd += arr.kc; if (i < n - 1) kd += arr.kc; Mx[i][i] = c(kd - e.m * w * w, w * (e.c + ce)); if (i > 0) Mx[i][i - 1] = c(-arr.kc); if (i < n - 1) Mx[i][i + 1] = c(-arr.kc); }
    for (let col = 0; col < n; col++) { let piv = col; for (let r = col + 1; r < n; r++) if (abs2(Mx[r][col]) > abs2(Mx[piv][col])) piv = r; [Mx[col], Mx[piv]] = [Mx[piv], Mx[col]]; [b[col], b[piv]] = [b[piv], b[col]];
      for (let r = col + 1; r < n; r++) { const fct = div(Mx[r][col], Mx[col][col]); for (let k = col; k < n; k++) Mx[r][k] = sub(Mx[r][k], mul(fct, Mx[col][k])); b[r] = sub(b[r], mul(fct, b[col])); } }
    const z = new Array(n);
    for (let i = n - 1; i >= 0; i--) { let acc = b[i]; for (let k = i + 1; k < n; k++) acc = sub(acc, mul(Mx[i][k], z[k])); z[i] = div(acc, Mx[i][i]); }
    let pl = 0; const each = z.map(zi => { const v2 = w * w * abs2(zi), i2 = arr.bl * arr.bl * v2 / (arr.rc + arr.rl) ** 2, p = 0.5 * arr.rl * i2; pl += p; return p; });
    return { p: pl, each, disp: z.map(zi => Math.sqrt(abs2(zi))) };
  }
  function halfPowerBW(f, p) { let i = 0; for (let k = 1; k < p.length; k++) if (p[k] > p[i]) i = k; const h = p[i] / 2; let lo = i, hi = i; while (lo > 0 && p[lo - 1] >= h) lo--; while (hi < p.length - 1 && p[hi + 1] >= h) hi++; return f[hi] - f[lo]; }

  /* ---------- slow speed drift, and the bench test plan (mirror raecn/scenarios.py, raecn/report.py) ---------- */
  const VERSION = '1.0.0';
  function driftAverage(s, points = 9) {
    const d = (s.vibration_drift_pct || 0) / 100;
    if (s.vibration_shape !== 'sine' || d <= 0) return null;
    const p = [];
    for (let i = 0; i < points; i++) { const u = (i + 0.5) / points * 2 - 1; p.push(evaluate({ ...s, vibration_freq_hz: s.vibration_freq_hz * (1 + d * u) }).p_delivered_w); }
    return { mean_w: p.reduce((a, b) => a + b, 0) / p.length, worst_w: Math.min(...p), best_w: Math.max(...p), f_lo_hz: s.vibration_freq_hz * (1 - d), f_hi_hz: s.vibration_freq_hz * (1 + d), points };
  }
  function pyG(x) {   // Python format(x, 'g')
    if (x === 0) return '0';
    const e = Math.floor(Math.log10(Math.abs(x)));
    if (e < -4 || e >= 6) { const m = parseFloat((x / 10 ** e).toPrecision(6)); return `${m}e${e < 0 ? '-' : '+'}${String(Math.abs(e)).padStart(2, '0')}`; }
    return String(parseFloat(x.toPrecision(6)));
  }
  const num = (x, sig = 3) => pyG(parseFloat(x.toPrecision(sig)));
  const PREFIX = { '-4': 'p', '-3': 'n', '-2': 'µ', '-1': 'm', 0: '', 1: 'k', 2: 'M', 3: 'G' };
  function eng(x, unit, sig = 3) {
    if (x == null || !isFinite(x)) return 'n/a';
    if (x === 0) return `0 ${unit}`;
    let e = Math.max(-4, Math.min(3, Math.floor(Math.log10(Math.abs(x)) / 3)));
    let m = parseFloat((x * 10 ** (-3 * e)).toPrecision(sig));
    if (Math.abs(m) >= 1000 && e < 3) { e += 1; m = parseFloat((x * 10 ** (-3 * e)).toPrecision(sig)); }
    return `${pyG(m)} ${PREFIX[e]}${unit}`;
  }
  const benchScenario = s => ({ ...s, vibration_shape: 'sine', output_circuit: 'resistor', pm_enabled: false, vibration_drift_pct: 0, em_drive_voltage_v: 0, charging_only: false });
  const STEPS = [0.1, 0.2, 0.5, 1, 2, 5, 10];
  const LAYOUT = { bimorph_series: 'bimorph (layers in series)', bimorph_parallel: 'bimorph (layers in parallel)', unimorph: 'unimorph' };
  function benchPlanData(s, tol = null) {
    const b = benchScenario(s), a = b.vibration_accel_m_s2, pz = isPiezo(b), rOpt = matchedLoad(b), rb = { ...b, load_resistance_ohm: rOpt };
    const r = evaluate(rb), fn = naturalFreq(b);
    let bw, cp = null, limit = null, strain = null, safe = null;
    if (pz) {
      bw = 2 * b.piezo_damping_ratio * fn; cp = piezoDevice(b).cp; limit = MATERIALS[b.piezo_material].strainUe || null; strain = r.piezo_strain_peak_ue;
      safe = limit && strain > 0 ? a * limit / strain : null;
    } else {
      bw = fn / b.quality_factor; const disp = r.displacement_peak_m;
      safe = b.max_stroke_mm > 0 && disp > 0 ? a * b.max_stroke_mm * 1e-3 / disp : null;
    }
    const level = safe ? Math.min(a, 0.8 * safe) : a;
    const loads = STEPS.map(k => parseFloat((rOpt * k).toPrecision(2)));
    const sweep = phasorApplies(rb) ? loads.map(x => evaluate({ ...rb, load_resistance_ohm: x }).p_delivered_w) : loads.map(() => null);
    return { version: VERSION, name: s.name, piezo: pz, accel: a, freq: b.vibration_freq_hz, temp: b.temperature_c, fn, bw, cp,
      voc: openCircuitVoltage(rb), r_opt: rOpt, p_opt: r.p_delivered_w, v_rms: r.load_voltage_rms_v, disp: r.displacement_peak_m,
      strain, limit, safe, level, loads, sweep, drift: s.vibration_shape === 'sine' ? driftAverage(s) : null, tol,
      circuit: s.output_circuit || 'resistor', pm: !!s.pm_enabled, notes: warnings(s) };
  }
  function designRows(s) {
    let rows;
    if (isPiezo(s)) rows = [['Harvester', `Piezo cantilever, ${LAYOUT[s.piezo_layout] || s.piezo_layout}`], ['Piezo material', s.piezo_material],
      ['Substrate', `${s.substrate_material}, ${num(s.substrate_thickness_mm)} mm`], ['Beam (free length × width)', `${num(s.beam_length_mm)} mm × ${num(s.beam_width_mm)} mm`],
      ['Piezo layer thickness', `${num(s.piezo_thickness_mm)} mm each`], ['Tip mass', `${num(s.tip_mass_g)} g`], ['Damping ratio assumed', num(s.piezo_damping_ratio)]];
    else rows = [['Harvester', 'Magnet and coil on a spring'], ['Resonance', eng(s.resonant_freq_hz, 'Hz')], ['Mechanical Q assumed', num(s.quality_factor)],
      ['Moving mass', `${num(s.mass_g)} g`], ['Coupling (Bl)', `${num(s.coupling_bl)} N/A`], ['Coil', `${eng(s.coil_resistance_ohm, 'Ω')}, ${num(s.coil_inductance_mh)} mH`]];
    if (s.air_drag_ns2_m2 > 0) rows.push(['Air drag coefficient', `${num(s.air_drag_ns2_m2)} N·s²/m²`]);
    if (s.bistable_well_mm > 0) rows.push(['Bistable wells', `±${num(s.bistable_well_mm)} mm`]);
    return rows;
  }
  const table = (rows, head = ['Item', 'Value']) => [`| ${head.join(' | ')} |`, '|' + '---|'.repeat(head.length), ...rows.map(r => `| ${r.join(' | ')} |`)];
  function benchPlan(s, tol = null) {
    const d = benchPlanData(s, tol), pz = d.piezo, a = d.accel, lv = d.level, G = 9.80665, at = s.temperature_c === 25 ? '' : pz ? ` at ${num(s.temperature_c)} °C` : ' at 25 °C';
    let L = [`# Bench test plan: ${d.name}`, '', `Made with RAECN ${d.version} (Justin Coup, New Future Now Studios). Every number here is a model prediction to be checked, not a measurement.`, '', '## 1. The design', ''];
    L = L.concat(table(designRows(s)));
    const cond = [['Vibration', `${num(a)} m/s² peak (${num(a / G)} g), sine at ${eng(d.freq, 'Hz')}`], ['Temperature', `${num(d.temp)} °C`]];
    if (s.vibration_drift_pct > 0 && s.vibration_shape === 'sine') cond.push(['Speed drift in the field', `±${num(s.vibration_drift_pct)} %`]);
    L = L.concat(['', '## 2. Test conditions', ''], table(cond));
    const pred = [['Natural frequency' + (pz ? ' (short circuit)' : ''), eng(d.fn, 'Hz')], ['Half-power bandwidth', eng(d.bw, 'Hz')]];
    pred.push(pz ? [`Capacitance${at} (LCR meter, 1 kHz)`, eng(d.cp, 'F')] : [`Coil resistance${at} (DC)`, eng(s.coil_resistance_ohm, 'Ω')]);
    pred.push(['Open-circuit voltage, peak', eng(d.voc, 'V')], ['Best load resistor', eng(d.r_opt, 'Ω')], ['Power into the best load', eng(d.p_opt, 'W')],
      ['Voltage across it, RMS', eng(d.v_rms, 'V')], [pz ? 'Tip motion, peak' : 'Mass motion, peak', `${num(d.disp * 1e3)} mm`]);
    if (pz) pred.push(['Peak strain in the piezo', `${Math.round(d.strain)} µε${d.limit ? ` (caution limit ${Math.round(d.limit)} µε)` : ''}`]);
    if (d.drift) pred.push([`Average power with ±${num(s.vibration_drift_pct)} % drift`, `${eng(d.drift.mean_w, 'W')} (worst ${eng(d.drift.worst_w, 'W')})`]);
    if (tol) pred.push(['Spread across builds (P10 to P90)', `${eng(tol.p10_w, 'W')} to ${eng(tol.p90_w, 'W')}`]);
    L = L.concat(['', '## 3. What the model predicts', '', `At ${num(a)} m/s² and ${eng(d.freq, 'Hz')}, into a plain resistor:`, ''], table(pred));
    if (d.circuit !== 'resistor' || d.pm) L.push('', 'The design uses a rectifier or power manager. Test the bare harvester with resistors first, as below, then add the circuit.');
    L.push('', '## 4. Equipment', '', '- Electrodynamic shaker with a controller, and a reference accelerometer on the shaker table',
      '- Oscilloscope or data logger with a 10 MΩ probe' + (pz ? ' (a 1 MΩ input loads a piezo noticeably)' : ''),
      `- Resistance decade box covering ${eng(d.loads[0], 'Ω')} to ${eng(d.loads[d.loads.length - 1], 'Ω')}`,
      '- LCR meter' + (pz ? ' (capacitance)' : ' (coil resistance and inductance)'), '- Thermometer or thermocouple near the device');
    if (s.temperature_c !== 25) L.push(`- Temperature chamber that holds ${num(s.temperature_c)} °C`);
    if (pz) L.push('- Optional: laser vibrometer for tip motion');
    L.push('', '## 5. Procedure', '');
    const st = [];
    if (pz) st.push(`Clamp the beam rigidly so the free length is exactly ${num(s.beam_length_mm)} mm. A loose clamp lowers the frequency and adds damping.`,
      `Before shaking, measure the capacitance: expect about ${eng(d.cp, 'F')}${at}. More than 10 % off means the material or thickness differs from the model; note it.`);
    else st.push('Mount the device firmly on the shaker table, with its motion along the shaking axis.', `Measure the coil's DC resistance: expect about ${eng(s.coil_resistance_ohm, 'Ω')}${at}.`);
    st.push(`Find the resonance: with the output open (probe only), sweep slowly from ${eng(d.fn * 0.8, 'Hz')} to ${eng(d.fn * 1.2, 'Hz')} at ${num(lv / 4)} m/s² and note the peak. The model expects ${eng(d.fn, 'Hz')}` + (pz ? ', and a little higher with the output open.' : '.'));
    st.push(`Measure the damping at the peak: the half-power bandwidth (the two frequencies where the voltage falls to 71 %) should be about ${eng(d.bw, 'Hz')}. Or let it ring down and use ζ = ln(A₀/Aₙ) / (2πn). This is the number the model is least sure of.`);
    st.push(`Load sweep at resonance and ${num(lv)} m/s²: connect each resistor in the table below, record the RMS voltage, and work out power = V² / R.`);
    st.push(`Amplitude check: repeat the best-load point at ${num(lv / 4)}, ${num(lv / 2)} and ${num(lv)} m/s². Power should rise four times for each doubling. Less than that means damping grows with amplitude (air drag or a slipping clamp).`);
    if (d.safe) st.push(`Do not exceed ${num(d.safe)} m/s² at resonance: the model says ${pz ? 'the piezo reaches its caution strain' : 'the mass uses its full stroke'} there.`);
    if (s.temperature_c !== 25) st.push(`Repeat the resonance and load sweep at ${num(s.temperature_c)} °C.`);
    st.push(`Bring back the measured frequency, damping, ${pz ? 'capacitance' : 'coil resistance'} and best-load power, and enter them in the sandbox to recalibrate.`);
    L = L.concat(st.map((t, i) => `${i + 1}. ${t}`));
    const rows = d.loads.map((x, i) => [eng(x, 'Ω'), '', '', d.sweep[i] != null ? eng(d.sweep[i], 'W') : 'n/a']);
    L = L.concat(['', `## 6. Data sheet: load sweep at ${num(lv)} m/s²`, ''], table(rows, ['Resistor', 'Measured V rms', 'Measured power', 'Predicted power']));
    if (lv !== a) L.push('', `Predicted powers are at ${num(a)} m/s². At ${num(lv)} m/s², scale them by (${num(lv)}/${num(a)})².`);
    L.push('', '## 7. Assumptions and model limits', '', '- The model is linear unless the design sets air drag, a nonlinear spring or bistable wells.',
      '- Material values are datasheet or published values; individual parts vary.', ...d.notes.map(n => `- ${n}`));
    return L.join('\n') + '\n';
  }

  /* ---------- energy storage and recalibration from lab data (mirror raecn/library.py, raecn/calibrate.py) ---------- */
  const YEAR_S = 365.25 * 86400;
  function storageReport(s, r, name, needW = 0) {
    const p = LIBRARY.storage[name], h0 = r.p_delivered_w, harvest = isFinite(h0) ? h0 : 0;
    const vdc = Math.max(openCircuitVoltage(s) - 2 * s.diode_drop_v, 0);
    let top, energy, leak, canCharge;
    if (p.kind === 'supercap') {
      top = Math.min(p.v_max, vdc); const bottom = s.pm_enabled ? s.pm_off_v : 0;
      energy = 0.5 * p.capacitance_f * Math.max(top * top - bottom * bottom, 0); leak = p.leak_ua * 1e-6 * top; canCharge = top > bottom;
    } else {
      top = p.v_max; energy = p.capacity_uah * 1e-6 * 3600 * p.v_nominal; leak = energy * p.self_discharge_pct_year / 100 / YEAR_S; canCharge = vdc >= p.v_max;
    }
    const net = harvest - leak;
    return { energy_j: energy, leak_w: leak, harvest_w: harvest, net_w: net, top_v: top, dc_max_v: vdc, can_charge: canCharge, starts: !s.pm_enabled || top >= s.pm_on_v,
      too_low: p.kind === 'supercap' && !s.pm_enabled && top < 1.8,
      fill_s: net > 0 && canCharge && energy > 0 ? energy / net : Infinity, backup_s: needW + leak > 0 ? energy / (needW + leak) : Infinity,
      leak_share: harvest > 0 ? leak / harvest : Infinity, kind: p.kind };
  }
  function ringdownZeta(peaks) {
    const a = peaks.map(Number).filter(x => x > 0), n = a.length;
    if (n < 2) throw new Error('need at least two positive peak heights');
    const xm = (n - 1) / 2, ym = a.reduce((t, v) => t + Math.log(v), 0) / n;
    let num = 0, den = 0; a.forEach((v, i) => { num += (i - xm) * (Math.log(v) - ym); den += (i - xm) ** 2; });
    const d = -num / den; if (d <= 0) throw new Error('the peaks do not decay');
    return d / Math.sqrt(4 * Math.PI ** 2 + d * d);
  }
  function vertex(x, y, i) {
    const [x0, x1, x2] = [x[i - 1], x[i], x[i + 1]], [y0, y1, y2] = [y[i - 1], y[i], y[i + 1]], den = (x0 - x1) * (x0 - x2) * (x1 - x2);
    const a = (x2 * (y1 - y0) + x1 * (y0 - y2) + x0 * (y2 - y1)) / den, b = (x2 * x2 * (y0 - y1) + x1 * x1 * (y2 - y0) + x0 * x0 * (y1 - y2)) / den;
    if (a >= 0) return [x1, y1];
    const xv = -b / (2 * a), c = y1 - a * x1 * x1 - b * x1; return [xv, a * xv * xv + b * xv + c];
  }
  function sweepPeak(freqs, volts) {
    const pts = freqs.map((f, i) => [f, Math.abs(volts[i])]).sort((u, v) => u[0] - v[0]), f = pts.map(p => p[0]), v = pts.map(p => p[1]);
    if (f.length < 3) throw new Error('need at least three points');
    let i = 0; for (let k = 1; k < v.length; k++) if (v[k] > v[i]) i = k;
    const [f0, v0] = i > 0 && i < f.length - 1 ? vertex(f, v, i) : [f[i], v[i]], half = v0 / Math.SQRT2;
    let lo = null, hi = null;
    for (let j = i; j > 0; j--) if (v[j - 1] < half && half <= v[j]) { lo = f[j - 1] + (half - v[j - 1]) / (v[j] - v[j - 1]) * (f[j] - f[j - 1]); break; }
    for (let j = i; j < f.length - 1; j++) if (v[j + 1] < half && half <= v[j]) { hi = f[j] + (v[j] - half) / (v[j] - v[j + 1]) * (f[j + 1] - f[j]); break; }
    const bw = lo != null && hi != null ? hi - lo : null, step = f[Math.min(i + 1, f.length - 1)] - f[Math.max(i - 1, 0)];
    return { f_peak_hz: f0, v_peak: v0, bandwidth_hz: bw, zeta: bw ? bw / (2 * f0) : null, coarse: !!bw && step / 2 > bw / 3 };
  }
  function loadSweepBest(ohms, vrms) {
    const pts = ohms.map((r, i) => [r, vrms[i]]).sort((u, v) => u[0] - v[0]);
    if (pts.length < 2 || pts[0][0] <= 0) throw new Error('need at least two positive resistances');
    const x = pts.map(p => Math.log10(p[0])), y = pts.map(p => p[1] ** 2 / p[0]);
    let i = 0; for (let k = 1; k < y.length; k++) if (y[k] > y[i]) i = k;
    const inner = i > 0 && i < x.length - 1, [xb, pb] = inner ? vertex(x, y, i) : [x[i], y[i]];
    return { r_best_ohm: 10 ** xb, p_best_w: pb, edge: !inner };
  }
  function goldenMax(fun, lo, hi, iters) {
    const g = (Math.sqrt(5) - 1) / 2; let c = hi - g * (hi - lo), d = lo + g * (hi - lo), fc = fun(c), fd = fun(d);
    for (let k = 0; k < iters; k++) {
      if (fc > fd) { hi = d; d = c; fd = fc; c = hi - g * (hi - lo); fc = fun(c); }
      else { lo = c; c = d; fc = fd; d = lo + g * (hi - lo); fd = fun(d); }
    }
    return fc > fd ? [c, fc] : [d, fd];
  }
  function peakPower(s) {
    let a, b;
    if (isPiezo(s)) { const d = piezoDevice(s); a = 0.9 * d.fn; b = 1.1 * d.foc; } else { const fn = naturalFreq(s); a = 0.9 * fn; b = 1.1 * fn; }
    const p = f => phasor({ ...s, vibration_freq_hz: f }).p_delivered_w;
    const grid = [], vals = []; for (let k = 0; k <= 20; k++) { grid.push(a + (b - a) * k / 20); vals.push(p(grid[k])); }
    let i = 0; for (let k = 1; k <= 20; k++) if (vals[k] > vals[i]) i = k;
    const [, pm] = goldenMax(p, grid[Math.max(i - 1, 0)], grid[Math.min(i + 1, 20)], 20);
    return Math.max(vals[i], pm);
  }
  const g3 = x => num(x);
  function matchPower(s, key, powerW, loadOhm, accel, span = 1, steps = 20, extra = null) {
    const v0 = s[key], b = { ...benchScenario(s), load_resistance_ohm: loadOhm, vibration_accel_m_s2: accel };
    const gap = x => peakPower({ ...b, [key]: v0 * 10 ** x }) - powerW;
    const xs = [], gs = []; for (let k = 0; k <= steps; k++) { xs.push(-span + 2 * span * k / steps); gs.push(gap(xs[k])); }
    let br = []; for (let k = 0; k < steps; k++) if ((gs[k] <= 0) !== (gs[k + 1] <= 0)) br.push([xs[k], xs[k + 1], gs[k]]);
    if (!br.length) {
      let k = 0; for (let j = 1; j <= steps; j++) if (gs[j] > gs[k]) k = j;
      const kl = Math.max(k - 1, 0), kh = Math.min(k + 1, steps), [xm, gm] = goldenMax(gap, xs[kl], xs[kh], 30);
      if (gm >= 0) br = [[xs[kl], xm, gs[kl]], [xm, xs[kh], gm]].filter(q => ((q[2] <= 0) !== (gap(q[1]) <= 0)) || q[0] === xm);
    }
    if (!br.length) {
      if (span < 1) return matchPower(s, key, powerW, loadOhm, accel, 1, 20, extra);
      const top = Math.max(...gs) + powerW, why = powerW > top ? `at most ${g3(top * 1e6)} µW` : 'it gives more even at a tenth of the coupling';
      return [s, `Measured power ${g3(powerW * 1e6)} µW is out of reach of this design (${why}); check the load, shaking level and units. Coupling left unchanged.`];
    }
    const solve = ([lo, hi, glo]) => { for (let k = 0; k < 25; k++) { const m = (lo + hi) / 2; if ((gap(m) <= 0) === (glo <= 0)) lo = m; else hi = m; } return (lo + hi) / 2; };
    br.sort((u, v) => Math.abs(u[0] + u[1]) - Math.abs(v[0] + v[1]));
    if (br.length > 1 && extra && extra.length) {
      const misfit = x => { const t = { ...b, [key]: v0 * 10 ** x }; return extra.filter(([r, pw]) => r > 0 && pw > 0).reduce((acc, [r, pw]) => acc + Math.log(peakPower({ ...t, load_resistance_ohm: r }) / pw) ** 2, 0); };
      const cands = br.slice(0, 2).map(solve), x = misfit(cands[0]) <= misfit(cands[1]) ? cands[0] : cands[1];
      return [{ ...s, [key]: v0 * 10 ** x }, 'picked'];
    }
    return [{ ...s, [key]: v0 * 10 ** solve(br[0]) }, br.length > 1 && span >= 1 ? 'two' : 'ok'];
  }
  function calibrate(s, o = {}) {
    const notes = [], pz = isPiezo(s), { freq_hz, zeta, capacitance_f, coil_ohm, power_w, load_ohm, accel_m_s2, load_points } = o, freqOpen = o.freq_open !== false;
    if (s.air_drag_ns2_m2 > 0 || s.duffing_beta_per_mm2 || s.bistable_well_mm > 0) {
      notes.push('Air drag and nonlinear springs switched off: the measured damping stands in for them at the tested shaking level.');
      s = { ...s, air_drag_ns2_m2: 0, duffing_beta_per_mm2: 0, bistable_well_mm: 0 };
    }
    if (pz && capacitance_f) { const c0 = piezoDevice(s).cp; s = { ...s, piezo_eps_scale: s.piezo_eps_scale * capacitance_f / c0 }; notes.push(`Capacitance ${g3(c0 * 1e9)} → ${g3(capacitance_f * 1e9)} nF (permittivity scale now ${g3(s.piezo_eps_scale)}).`); }
    if (!pz && coil_ohm) { notes.push(`Coil resistance ${g3(s.coil_resistance_ohm)} → ${g3(coil_ohm)} Ω.`); s = { ...s, coil_resistance_ohm: coil_ohm }; }
    const f0 = naturalFreq(s), m0 = s.tip_mass_g, l0 = s.beam_length_mm, z0 = s.piezo_damping_ratio, q0 = s.quality_factor;
    const key = pz ? 'piezo_d31_scale' : 'coupling_bl', k0 = s[key]; let fTarget = null, powerNote = null;
    for (let pass = 0; pass < 6; pass++) {
      const kBefore = s[key];
      if (freq_hz) {
        fTarget = freq_hz; if (pz && freqOpen) { const d = piezoDevice(s); fTarget = freq_hz * d.fn / d.foc; }
        const t = tuned({ ...s, vibration_freq_hz: fTarget }); s = { ...t, vibration_freq_hz: s.vibration_freq_hz };
      }
      if (zeta) { let zm = zeta; if (pz && freqOpen) { const d = piezoDevice(s); zm = zeta * d.foc / d.fn; } s = pz ? { ...s, piezo_damping_ratio: zm } : { ...s, quality_factor: 1 / (2 * zeta) }; }
      if (!(power_w && load_ohm && accel_m_s2)) break;
      const first = powerNote === null, [s2, note] = first ? matchPower(s, key, power_w, load_ohm, accel_m_s2, 1, 20, load_points) : matchPower(s, key, power_w, load_ohm, accel_m_s2, 0.05, 4, load_points);
      s = s2; powerNote = first || !['ok', 'two', 'picked'].includes(note) ? note : powerNote;
      if (Math.abs(s[key] / kBefore - 1) < 1e-4 || !(freq_hz && pz && freqOpen)) break;
    }
    if (freq_hz) {
      if (pz) { const what = s.beam_length_mm === l0 ? `tip mass ${g3(m0)} → ${g3(s.tip_mass_g)} g` : `beam length ${g3(l0)} → ${g3(s.beam_length_mm)} mm`;
        notes.push(`Resonance ${g3(f0)} → ${g3(fTarget)} Hz (short circuit) by changing the ${what}. That stands in for whatever moved it: clamp, thickness or mass.`); }
      else notes.push(`Resonance ${g3(f0)} → ${g3(fTarget)} Hz.`);
    }
    if (zeta) notes.push(pz ? `Damping ratio ${g3(z0)} → ${g3(s.piezo_damping_ratio)}` + (freqOpen && Math.abs(s.piezo_damping_ratio / zeta - 1) > 5e-4 ? ` (measured ${g3(zeta)} with the output open, where it rings faster).` : '.') : `Mechanical Q ${g3(q0)} → ${g3(1 / (2 * zeta))}.`);
    if (['ok', 'two', 'picked'].includes(powerNote)) {
      notes.push(`Power matched to ${g3(power_w * 1e6)} µW at ${g3(load_ohm)} Ω and ${g3(accel_m_s2)} m/s²: ${pz ? 'piezo coupling (d31) scale' : 'coupling Bl'} ${g3(k0)} → ${g3(s[key])}.`);
      if (powerNote === 'two') notes.push("Two couplings give that power (a weaker and a stronger one); this is the one nearer the design. A second load resistor's power would tell them apart.");
      if (powerNote === 'picked') notes.push('Two couplings give that power; the other load-sweep points picked this one.');
    } else if (powerNote) notes.push(powerNote);
    if (!notes.length) notes.push('Nothing entered, so nothing changed.');
    return [s, notes];
  }

  /* ---------- design map, charge timeline, several beams for drift (mirror raecn/visual.py, raecn/design.py) ---------- */
  const linearBench = s => ({ ...benchScenario(s), air_drag_ns2_m2: 0, duffing_beta_per_mm2: 0, bistable_well_mm: 0 });
  function designMap(s, xKey, xs, yKey, ys) {
    const b = linearBench(s), lim = isPiezo(b) ? (MATERIALS[b.piezo_material].strainUe || null) : null, power = [], ok = [], strain = [];
    for (const y of ys) {
      const pr = [], or = [], sr = [];
      for (const x of xs) {
        const t = { ...b, [xKey]: x, [yKey]: y }; let p, e = null, good;
        try {
          const r = phasor(t); p = r.p_delivered_w;
          if (isPiezo(t)) { e = strainMetrics(t, r).piezo_strain_peak_ue; good = !lim || e <= lim; }
          else good = t.max_stroke_mm <= 0 || r.displacement_peak_m * 1e3 <= t.max_stroke_mm;
        } catch (err) { p = NaN; e = null; good = false; }
        pr.push(p); or.push(good); sr.push(e);
      }
      power.push(pr); ok.push(or); strain.push(sr);
    }
    return { power_w: power, ok, strain_ue: strain, limit_ue: lim };
  }
  function chargeTimeline(s, harvestW, name, needW = 0, horizon = null, steps = 300, sub = 40) {
    const p = LIBRARY.storage[name], vdc = Math.max(openCircuitVoltage(s) - 2 * s.diode_drop_v, 0), cap = p.kind === 'supercap';
    let top, eFull, onV = null, offV = null, charges;
    if (cap) { top = Math.min(p.v_max, vdc); eFull = 0.5 * p.capacitance_f * top * top; onV = s.pm_enabled ? s.pm_on_v : 1.8; offV = s.pm_enabled ? s.pm_off_v : 1.8; charges = top > 0; }
    else { top = p.v_max; eFull = p.capacity_uah * 1e-6 * 3600 * p.v_nominal; charges = vdc >= p.v_max; }
    const rate = p.self_discharge_pct_year / 100 / YEAR_S, leak = e => cap ? p.leak_ua * 1e-6 * Math.sqrt(2 * e / p.capacitance_f) : e * rate;
    const pin = charges ? harvestW : 0;
    if (horizon == null) { const net = pin - leak(eFull), fill = net > 0 ? eFull / net : 86400; horizon = Math.min(Math.max(3 * fill, 60), 30 * 86400); }
    const dt = horizon / (steps * sub), tOut = [0], level = [0], frac = [0];
    let e = 0, on = false, firstOn = null, fullAt = null, onTotal = 0;
    for (let k = 0; k < steps; k++) {
      let nOn = 0;
      for (let j = 0; j < sub; j++) {
        if (cap) { const v = Math.sqrt(2 * e / p.capacitance_f); on = !on ? v >= onV : v >= offV; } else on = e > 0;
        if (on && needW > 0) { nOn++; if (firstOn === null) firstOn = (k * sub + j) * dt; }
        const de = (e < eFull ? pin : 0) - leak(e) - (on ? needW : 0);
        e = Math.min(Math.max(e + de * dt, 0), eFull);
        if (fullAt === null && eFull > 0 && e >= 0.99 * eFull) fullAt = (k * sub + j + 1) * dt;
      }
      onTotal += nOn; tOut.push((k + 1) * sub * dt);
      level.push(cap ? Math.sqrt(2 * e / p.capacitance_f) : (eFull > 0 ? 100 * e / eFull : 0)); frac.push(nOn / sub);
    }
    return { t_s: tOut, level, on_frac: frac, unit: cap ? 'V' : '%', top: cap ? top : 100, on_v: onV, off_v: offV, first_on_s: firstOn, full_s: fullAt,
      on_share: needW > 0 ? onTotal / (steps * sub) : null, horizon_s: horizon, charges };
  }
  function bbElement(base, n, f) {
    let e = isPiezo(base) ? { ...base, beam_width_mm: base.beam_width_mm / n } : { ...base, mass_g: base.mass_g / n, coupling_bl: base.coupling_bl / Math.sqrt(n) };
    e = { ...tuned({ ...e, vibration_freq_hz: f }), vibration_freq_hz: f };
    return { ...e, load_resistance_ohm: matchedLoad(e) };
  }
  const arrayPower = (els, f) => els.reduce((t, e) => t + phasor({ ...e, vibration_freq_hz: f }).p_delivered_w, 0);
  function broadbandSplit(s, driftPct, nMax = 6, nSpreads = 12, points = 21) {
    const d = driftPct / 100; if (!(d > 0)) throw new Error('set a speed drift above 0 %');
    const f0 = s.vibration_freq_hz, base = { ...linearBench(s), vibration_drift_pct: 0 }, band = [];
    for (let k = 0; k < points; k++) band.push(f0 * (1 + d * ((k + 0.5) / points * 2 - 1)));
    const score = els => { const p = band.map(f => arrayPower(els, f)); return [p.reduce((a, b) => a + b, 0) / p.length, Math.min(...p)]; };
    const better = (w, m, o) => w > o.worst_w || (w === o.worst_w && m > o.mean_w);
    const one = [bbElement(base, 1, f0)], [m1, w1] = score(one), rows = [{ n: 1, spread: 0, mean_w: m1, worst_w: w1 }];
    let best = { n: 1, spread: 0, elems: one, mean_w: m1, worst_w: w1 };
    for (let n = 2; n <= nMax; n++) {
      let top = null;
      for (let j = 1; j <= nSpreads; j++) {
        const sp = 2.4 * d * j / nSpreads, els = [];
        for (let i = 0; i < n; i++) els.push(bbElement(base, n, f0 * (1 + sp * (i / (n - 1) - 0.5))));
        const [m, w] = score(els);
        if (top === null || better(w, m, top)) top = { n, spread: sp, elems: els, mean_w: m, worst_w: w };
      }
      rows.push({ n: top.n, spread: top.spread, mean_w: top.mean_w, worst_w: top.worst_w });
      if (better(top.worst_w, top.mean_w, best)) best = top;
    }
    const fc = []; for (let k = 0; k <= 80; k++) fc.push(f0 * (1 + 1.6 * d * (k / 80 * 2 - 1)));
    return { f0_hz: f0, drift_pct: driftPct, band_hz: [f0 * (1 - d), f0 * (1 + d)], single: { mean_w: m1, worst_w: w1, elems: one }, best, by_n: rows, f_hz: fc,
      single_curve: fc.map(f => arrayPower(one, f)), best_curve: fc.map(f => arrayPower(best.elems, f)), element_curves: best.elems.map(e => fc.map(f => arrayPower([e], f))) };
  }
  /* mode shape of a clamped-free beam (first mode), tip = 1, and its curvature (root = 1) */
  const BL1 = 1.8751040687, SIG1 = (Math.cosh(BL1) + Math.cos(BL1)) / (Math.sinh(BL1) + Math.sin(BL1));
  function modeShape(xi) { const b = BL1 * xi, raw = u => Math.cosh(u) - Math.cos(u) - SIG1 * (Math.sinh(u) - Math.sin(u)); return raw(b) / raw(BL1); }
  function modeCurvature(xi) { const b = BL1 * xi, raw = u => Math.cosh(u) + Math.cos(u) - SIG1 * (Math.sinh(u) + Math.sin(u)); return raw(b) / raw(0); }

  /* ---------- heat harvesting with a thermoelectric module (mirror raecn/thermal.py) ---------- */
  function interp1(x, xs, ys) {
    if (x <= xs[0]) return ys[0]; if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
    for (let i = 0; i < xs.length - 1; i++) if (x <= xs[i + 1]) { const u = (x - xs[i]) / (xs[i + 1] - xs[i]); return ys[i] + u * (ys[i + 1] - ys[i]); }
    return ys[ys.length - 1];
  }
  function tegReport(name, tHot, tAir, thetaSink) {
    const p = LIBRARY.teg[name], span = Math.max(tHot - tAir, 0); let th = p.theta_k_w[0], dt = 0, tm = tHot;
    for (let k = 0; k < 20; k++) { dt = span * th / (th + Math.max(thetaSink, 0)); tm = tHot - dt / 2; const tn = interp1(tm, p.t_mean_c, p.theta_k_w); if (Math.abs(tn - th) < 1e-12) break; th = tn; }
    const sb = interp1(tm, p.t_mean_c, p.seebeck_v_k), r = interp1(tm, p.t_mean_c, p.r_ohm), voc = sb * dt, pw = voc * voc / (4 * r), q = th > 0 ? dt / th : 0;
    return { dt_k: dt, t_mean_c: tm, voc_v: voc, r_ohm: r, p_w: pw, v_load_v: voc / 2, heat_w: q, efficiency: q > 0 ? pw / q : 0, theta_k_w: th, too_hot: tHot > p.max_hot_c, needs_boost: voc / 2 < 1 };
  }

  return { TAU, G0, device, steady, phasor, simulate, evaluate, phasorApplies, optimalLoad, driveFreq, isPiezo, piezoDevice, piezoSteady,
    naturalFreq, tuned, matchedLoad, reverseDesign, lifetimeNote, warnings, temperatureNotes, modeFrequencies: (s, n = 4) => modes(beamOf(s), n).map(d => d.w / TAU), materialAt, TEMP_DATA, LIBRARY, openCircuitVoltage, strainCheck, strainMetrics, MATERIALS, SUBSTRATES, mulberry32, randomSamples, fromSamples, parseCSV, sampler,
    stepSweep, tolerance, budget, fom, linkTuned, linkInfo, linkSteady, arraySpread, arraySteady, halfPowerBW, DEFAULT_TOL, VERSION, driftAverage, benchPlan, benchPlanData, eng, storageReport, ringdownZeta, sweepPeak, loadSweepBest, peakPower, calibrate, designMap, chargeTimeline, broadbandSplit, linearBench, modeShape, modeCurvature, tegReport };
})();
if (typeof module !== 'undefined') module.exports = RAECN;
