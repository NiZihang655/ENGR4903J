function receipt = verify_two_day_probe(folder, simOut, receipt)
% Verify 48-hour readiness-aligned native Simulink outputs and midnight continuity.
if nargin == 1
    saved = load(fullfile(folder, 'simulation_output.mat'), 'simOut', 'receipt');
    simOut = saved.simOut;
    receipt = saved.receipt;
end

clock = simOut.get('DayTime');
elapsed = double(clock.Data(:));
clockTime = double(clock.Time(:));
offset = clockTime(end) - elapsed(end);

% 1. Verify full 48 physical hours (172,800 effective seconds) without pause or reset
assert(abs(elapsed(end) - 172800) < 1e-3, 'TwoDayVerify:Duration', ...
    'Expected 172800 effective seconds, got %.6f', elapsed(end));
active = elapsed > 0;
assert(any(active) && max(abs(clockTime(active) - offset - elapsed(active))) < 1e-3, ...
    'TwoDayVerify:Clock', 'Ready-gated clock paused, drifted, or reset.');

% 2. Align all 60-second sampled channels on the exact 0:60:172800 grid (2881 samples)
expectedGrid = (0:60:172800)';
baseNames = { ...
    'DayScheduleStatus', ...
    'DayPowerW_Hospital', 'DayCurrentA_Hospital', 'DayVoltageV_Hospital', ...
    'DaySwitch_Hospital', 'DayAvailability_Hospital', 'DayTargetPower_Hospital', ...
    'DayPowerW_PV1', 'DayPowerW_PV2', 'DayPowerW_WT1', 'DayPowerW_Gen1', 'DayPowerW_Gen2', ...
    'DayPowerW_DESD1', 'DayPowerW_DESD2', 'DayPowerW_DESD3', 'DayPowerW_DESD4', ...
    'DaySOCPercent_DESD1', 'DaySOCPercent_DESD2', 'DaySOCPercent_DESD3', 'DaySOCPercent_DESD4', ...
    'DayVoltageV_DESD1', 'DayVoltageV_DESD2', 'DayVoltageV_DESD3', 'DayVoltageV_DESD4', ...
    'DayAllowedPower_DESD1', 'DayAllowedPower_DESD2', 'DayAllowedPower_DESD3', 'DayAllowedPower_DESD4'};

optionalNames = {'DayGridCurrentA', 'DayCtrlState_DESD1', 'DayCtrlState_Hospital'};
availableVars = simOut.who;
names = baseNames;
for k = 1:numel(optionalNames)
    if ismember(optionalNames{k}, availableVars)
        names{end+1} = optionalNames{k}; %#ok<AGROW>
    end
end

signals = table(expectedGrid, 'VariableNames', {'EffectiveSeconds'});
for k = 1:numel(names)
    sig = simOut.get(names{k});
    ts = double(sig.Time(:)) - offset;
    vals = double(sig.Data(:));
    keep = ts >= -1e-5 & ts <= 172800 + 1e-5;
    tsKeep = ts(keep);
    valsKeep = vals(keep);
    assert(numel(tsKeep) == numel(expectedGrid) && max(abs(tsKeep - expectedGrid)) < 1e-4, ...
        'TwoDayVerify:GridMismatch', 'Signal %s sample count %d != %d.', ...
        names{k}, numel(tsKeep), numel(expectedGrid));
    assert(all(isfinite(valsKeep)), 'TwoDayVerify:NonFinite', 'Non-finite values in %s.', names{k});
    signals.(names{k}) = valsKeep;
end

if ismember('DayGridCurrentA', signals.Properties.VariableNames)
    signals.DayGridPowerW = 500.0 * signals.DayGridCurrentA;
end

writetable(signals, fullfile(folder, 'measured.csv'));

% 3. Verify optimizer convergence and storage energy conservation across ALL 48 hours (including midnight!)
assert(signals.DayScheduleStatus(1) == 1 && all(signals.DayScheduleStatus == 1), ...
    'TwoDayVerify:Optimizer', 'Optimizer did not stay converged across 48 hours.');

capacitiesWh = [12000, 9000, 16000, 10000];
energyBalanceMaxErrWh = zeros(1, 4);
midnightBoundary = struct();

idxPre  = find(abs(expectedGrid - 86340) < 1e-4, 1); % D1 23:59
idxMid  = find(abs(expectedGrid - 86400) < 1e-4, 1); % D1 24:00 / D2 00:00
idxPost = find(abs(expectedGrid - 86460) < 1e-4, 1); % D2 00:01
idxEnd  = numel(expectedGrid);                       % D2 24:00 (172800 s)

for k = 1:4
    socCol = signals.(sprintf('DaySOCPercent_DESD%d', k));
    pwrCol = signals.(sprintf('DayPowerW_DESD%d', k));
    % Allow 0.05 percentage points (~5 Wh) for Break Alg Loop3 Transfer Fcn 1-step decay at 10%/80% guard limits
    assert(all(socCol >= 10 - 0.05 & socCol <= 80 + 0.05), ...
        'TwoDayVerify:SOCBounds', 'DESD%d SOC out of [10, 80]%% bounds (min=%.4f, max=%.4f).', k, min(socCol), max(socCol));
    measuredWh = capacitiesWh(k) * socCol / 100.0;
    auditWh = measuredWh(1) - [0; cumsum(pwrCol(1:end-1)) / 60.0];
    energyBalanceMaxErrWh(k) = max(abs(measuredWh - auditWh));
    assert(energyBalanceMaxErrWh(k) < 0.2, 'TwoDayVerify:EnergyReset', ...
        'DESD%d 48h energy integral discrepancy %.6f Wh (possible midnight reset!).', k, energyBalanceMaxErrWh(k));

    % Specifically check the single 60s step across midnight (86340 -> 86400 -> 86460)
    stepErr1 = abs((measuredWh(idxMid) - measuredWh(idxPre)) - (-pwrCol(idxPre) / 60.0));
    stepErr2 = abs((measuredWh(idxPost) - measuredWh(idxMid)) - (-pwrCol(idxMid) / 60.0));
    assert(stepErr1 < 0.1 && stepErr2 < 0.1, 'TwoDayVerify:MidnightStep', ...
        'DESD%d midnight step jump detected (%.6f, %.6f Wh).', k, stepErr1, stepErr2);
    midnightBoundary.(sprintf('DESD%d_midnight_step_err_Wh', k)) = [stepErr1, stepErr2];
end

midnightBoundary.sample_seconds = [86340, 86400, 86460, 172800];
midnightBoundary.DESD1_soc_pct = signals.DaySOCPercent_DESD1([idxPre, idxMid, idxPost, idxEnd])';
midnightBoundary.DESD2_soc_pct = signals.DaySOCPercent_DESD2([idxPre, idxMid, idxPost, idxEnd])';
midnightBoundary.DESD3_soc_pct = signals.DaySOCPercent_DESD3([idxPre, idxMid, idxPost, idxEnd])';
midnightBoundary.DESD4_soc_pct = signals.DaySOCPercent_DESD4([idxPre, idxMid, idxPost, idxEnd])';
midnightBoundary.Hospital_switch = signals.DaySwitch_Hospital([idxPre, idxMid, idxPost, idxEnd])';
midnightBoundary.Hospital_power_W = signals.DayPowerW_Hospital([idxPre, idxMid, idxPost, idxEnd])';
midnightBoundary.Hospital_current_A = signals.DayCurrentA_Hospital([idxPre, idxMid, idxPost, idxEnd])';
if ismember('DayCtrlState_DESD1', signals.Properties.VariableNames)
    midnightBoundary.DESD1_ctrl_state = signals.DayCtrlState_DESD1([idxPre, idxMid, idxPost, idxEnd])';
    midnightBoundary.Hospital_ctrl_state = signals.DayCtrlState_Hospital([idxPre, idxMid, idxPost, idxEnd])';
end
if ismember('DayGridPowerW', signals.Properties.VariableNames)
    midnightBoundary.Grid_power_W = signals.DayGridPowerW([idxPre, idxMid, idxPost, idxEnd])';
end

% 4. Verify Hospital hourly steady-state target, measured power, current, and switch across all 48 hours
hospHourly = struct('hour_index_0based', num2cell(0:47), ...
    'day', num2cell([ones(1,24), 2*ones(1,24)]), ...
    'hour_of_day', num2cell([0:23, 0:23]));
closed48 = receipt.hospital_closed_48h;
gate48 = receipt.hospital_gate_48h;
forecast48 = [receipt.hospital_forecast_W(1, :), receipt.hospital_forecast_W(2, :)];

for h = 1:48
    tStart = (h - 1) * 3600;
    tEnd = h * 3600;
    % Steady-state minutes inside hour (exclude boundary transition minutes)
    mask = expectedGrid >= tStart + 120 & expectedGrid <= tEnd - 120;
    expectedTarget = forecast48(h) * gate48(h);
    targetErr = max(abs(signals.DayTargetPower_Hospital(mask) - expectedTarget));
    swErr = max(abs(signals.DaySwitch_Hospital(mask) - closed48(h)));
    assert(targetErr < 1e-5, 'TwoDayVerify:HospTarget', 'Hour %d target error %.6f W', h-1, targetErr);
    assert(swErr < 1e-9, 'TwoDayVerify:HospSwitch', 'Hour %d switch error %.6f', h-1, swErr);
    if closed48(h) == 0 || gate48(h) == 0
        assert(max(abs(signals.DayCurrentA_Hospital(mask))) < 0.02, 'TwoDayVerify:IsolatedCurrent', ...
            'Hour %d isolated current %.6f A exceeds 0.02 A.', h-1, max(abs(signals.DayCurrentA_Hospital(mask))));
        assert(max(abs(signals.DayPowerW_Hospital(mask))) < 1.0, 'TwoDayVerify:IsolatedPower', ...
            'Hour %d isolated power %.6f W exceeds 1.0 W.', h-1, max(abs(signals.DayPowerW_Hospital(mask))));
    end
    hospHourly(h).forecast_W = forecast48(h);
    hospHourly(h).applied_target_W = mean(signals.DayTargetPower_Hospital(mask));
    hospHourly(h).measured_power_mean_W = mean(signals.DayPowerW_Hospital(mask));
    hospHourly(h).measured_current_mean_A = mean(signals.DayCurrentA_Hospital(mask));
    hospHourly(h).switch_closed = mean(signals.DaySwitch_Hospital(mask));
end

receipt.readyAtSolverSeconds = offset;
receipt.solverEndSeconds = clockTime(end);
receipt.endEffectiveSeconds = elapsed(end);
receipt.sampleCount = numel(expectedGrid);
receipt.loggedSignals = signals.Properties.VariableNames;
receipt.energyBalanceMaxErrWh = energyBalanceMaxErrWh;
receipt.socStartPercent = [signals.DaySOCPercent_DESD1(1), signals.DaySOCPercent_DESD2(1), ...
    signals.DaySOCPercent_DESD3(1), signals.DaySOCPercent_DESD4(1)];
receipt.socMidnightPercent = [signals.DaySOCPercent_DESD1(idxMid), signals.DaySOCPercent_DESD2(idxMid), ...
    signals.DaySOCPercent_DESD3(idxMid), signals.DaySOCPercent_DESD4(idxMid)];
receipt.socEndPercent = [signals.DaySOCPercent_DESD1(idxEnd), signals.DaySOCPercent_DESD2(idxEnd), ...
    signals.DaySOCPercent_DESD3(idxEnd), signals.DaySOCPercent_DESD4(idxEnd)];
receipt.midnightBoundary = midnightBoundary;
receipt.hospitalHourly = hospHourly;

writelines(string(jsonencode(receipt, 'PrettyPrint', true)), fullfile(folder, 'receipt.json'));
end
