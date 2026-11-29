function receipt = run_two_day_probe(reference, folder, variant, options)
% Stage 01: native 48-hour continuous Simulink electrical simulation on an isolated job copy.
% reference: completed single-day built job folder (e.g. day_reference).
% folder:    new isolated output directory for this two-day run.
% variant:   'A' (baseline), 'B' (raise D2 Hospital forecast),
%            'C' (isolate & restore D2 Hospital), 'D' (non-default midnight SOC & switch),
%            'B_reopt' (raise D2 Hospital forecast + native D2 consensus re-dispatch).
if nargin < 4 || isempty(options)
    options = struct();
end
variant = char(string(variant));
assert(ismember(variant, {'A','B','C','D','B_reopt'}), 'TwoDayProbe:Variant', 'Unsupported variant: %s', variant);
assert(~isfolder(folder), 'TwoDayProbe:Exists', 'Target folder already exists: %s', folder);

model = 'simulator_uncertainty';
assert(~bdIsLoaded(model), 'TwoDayProbe:Loaded', 'Run the probe when %s is not already loaded.', model);
oldDir = pwd;
oldPath = path;
cleanup = onCleanup(@() restoreModel(model, oldDir, oldPath));

mkdir(folder);
copyfile(fullfile(reference, [model '.slx']), folder);
copyfile(fullfile(reference, '*.m'), folder);
copyfile(fullfile(reference, 'Output'), fullfile(folder, 'Output'));
copyfile(fullfile(reference, 'Resources'), fullfile(folder, 'Resources'));
copyfile(fullfile(reference, 'compiled.json'), folder);

forecastFile = fullfile(folder, 'Output', 'forecasted_data_1h.mat');
day1 = load(forecastFile);
day2 = day1;

% Define variant-specific Day 2 inputs and boundary conditions
d2BoostHours = 9:21;   % D2 08:00 through 20:59 (1-based hours 9..21)
d2IsolateHours = 11:14; % D2 10:00 through 13:59 (1-based hours 11..14)
d1BoundaryIsolateHours = [24, 25]; % D1 23:00 through D2 00:59 across midnight (48h indices 24..25)

if isfield(options, 'frozenProfileJob')
    % Profile-only experiment: all electrical events and targets remain
    % those of the reference job. Phase 03 translates new physical events.
    assert(strcmp(variant,'B_reopt'),'Frozen profiles require native D2 replanning.');
    inputDir = options.frozenProfileJob;
    inputs = jsondecode(fileread(fullfile(inputDir,'input_receipt.json')));
    scene = jsondecode(fileread(fullfile(inputDir,'scenario.json')));
    assert(strcmp(inputs.schema,'native_multiday_inputs_v1') && numel(inputs.days)==2 ...
        && isempty(scene.events) && isempty(scene.terminal_soc_percent), ...
        'Expected a two-day profile-only input for this reference experiment.');
    for number=1:2
        entry=inputs.days(number);
        assert(entry.day==number && ~isempty(regexp(entry.sha256,'^[a-f0-9]{64}$','once')));
        profile=fullfile(inputDir,'profiles',[entry.sha256 '.mat']);
        bytes=java.nio.file.Files.readAllBytes(java.io.File(profile).toPath());
        md=java.security.MessageDigest.getInstance('SHA-256');
        digest=lower(reshape(dec2hex(typecast(md.digest(bytes),'uint8'),2).',1,[]));
        assert(strcmp(digest,entry.sha256),'Frozen forecast hash mismatch.');
        if number==1
            assert(isequaln(day1,load(profile)),'D1 must match the measured reference day.');
        else
            day2=load(profile);
        end
    end
elseif ismember(variant, {'B', 'B_reopt'})
    day2.Load_profile(2, d2BoostHours) = 1.25 * day1.Load_profile(2, d2BoostHours);
end
save(fullfile(folder, 'day2_forecast.mat'), '-struct', 'day2');

cfg = read_day_configuration(fullfile(folder, 'compiled.json'));
agentNames = cfg.agent_order; % 13 agents in canonical order

% Prepare component 48-hour gate and switch tables
compOverrides = struct();
for k = 1:numel(cfg.components)
    p = cfg.components(k);
    closed48 = double([p.closed(:); p.closed(:)]');
    enabled48 = double([p.enabled(:); p.enabled(:)]');
    if strcmp(variant, 'C') && strcmp(p.id, 'Hospital')
        closed48(24 + d2IsolateHours) = 0;
    elseif strcmp(variant, 'D') && strcmp(p.id, 'Hospital')
        closed48(d1BoundaryIsolateHours) = 0;
    end
    gate48 = enabled48 .* closed48;
    compOverrides.(p.id) = struct('closed', closed48, 'enabled', enabled48, 'gate', gate48);
end

% Optional native Day-2 consensus re-optimization (for B_reopt)
useD2Override = zeros(1, 13);
d2Plans = zeros(13, 24);
d2ReoptReceipt = struct('executed', false);

if ismember(variant, {'B', 'D'})
    % In Variant B, LoadAgent2 (agent index 5 = Hospital) receives Day 2's absolute forecast [1x24] W.
    hospIdx = find(strcmp(agentNames, 'LoadAgent2'), 1);
    useD2Override(hospIdx) = 1;
    d2Plans(hospIdx, :) = reshape(double(day2.Load_profile(2, :)), 1, 24);
elseif strcmp(variant, 'B_reopt')
    % Solve Day 2's 24-hour multi-agent dispatch natively using Day 1 reference end SOC and day2_forecast.mat
    refVer = jsondecode(fileread(fullfile(reference, 'initial_soc_verification.json')));
    d1EndSocPct = reshape(double(refVer.measured_end_percent), 1, 4);
    d2SolveDir = fullfile(folder, 'd2_consensus_solve');
    d2ReoptReceipt = solveDay2Consensus(reference, d2SolveDir, day2, d1EndSocPct, agentNames);
    useD2Override(:) = 1;
    d2Plans = d2ReoptReceipt.plans;
end

% Non-default midnight SOC target for Variant D (35%, 62%, 40%, 58% instead of default 50%)
overrideETarget = [];
if strcmp(variant, 'D')
    overrideETarget = [0.35, 0.62, 0.40, 0.58] .* [12000, 9000, 16000, 10000];
end

probeConfig = struct( ...
    'variant', variant, ...
    'agent_names', {agentNames}, ...
    'use_d2_override', useD2Override, ...
    'd2_plans', d2Plans, ...
    'components', compOverrides, ...
    'override_E_target_Wh', overrideETarget);
save(fullfile(folder, 'probe_config.mat'), '-struct', 'probeConfig');
writeOverridesScript(fullfile(folder, 'apply_two_day_overrides.m'));

% Load and configure the isolated 48-hour Simulink model copy
cd(folder);
load_system(fullfile(folder, [model '.slx']));
assert(strcmpi(get_param(model, 'FileName'), fullfile(folder, [model '.slx'])), 'TwoDayProbe:ModelPath', 'Wrong model loaded.');

ws = get_param(model, 'ModelWorkspace');
assignin(ws, 'DayJobConfiguration', struct( ...
    'compiled_file', fullfile(folder, 'compiled.json'), ...
    'output_dir', folder, ...
    'forecast_file', forecastFile));

% 1. Update BOTH 24h stop thresholds (added DayEnd AND native hidden GenAgent1 Constant1) to 172800 s (48h)
set_param([model '/DayEnd'], 'Value', '172800');
nativeStopConst = sprintf('%s/GenAgent1/Infrastructure/Enabled Clock/Enabled\nSubsystem/Constant1', model);
if getSimulinkBlockHandle(nativeStopConst) == -1
    % Fallback search in case newline differs
    candidates = find_system([model '/GenAgent1/Infrastructure/Enabled Clock'], ...
        'LookUnderMasks', 'all', 'BlockType', 'Constant', 'Name', 'Constant1');
    assert(isscalar(candidates), 'TwoDayProbe:NativeStop', 'Cannot locate GenAgent1 native 86400 stop constant.');
    nativeStopConst = candidates{1};
end
set_param(nativeStopConst, 'Value', '172800');

% 2. Expand all 13 physical/control dispatch lookup tables from 24h (1440 min) to 48h (2880 min)
sf = sfroot;
tables = find_system(model, 'LookUnderMasks', 'all', 'BlockType', 'Lookup_n-D');
dispatchTables = {};
for k = 1:numel(tables)
    block = tables{k};
    if ~strcmp(get_param(block, 'TableSource'), 'Input port'), continue; end
    agentIdx = matchAgentIndex(block, agentNames);
    agentName = agentNames{agentIdx};
    pc = get_param(block, 'PortConnectivity');
    fnBlock = getfullname(pc(2).SrcBlock);
    bpBlock = getfullname(pc(3).SrcBlock);
    set_param(bpBlock, 'Value', '0:60:172740');

    chart = sf.find('-isa', 'Stateflow.EMChart', 'Path', fnBlock);
    assert(isscalar(chart), 'TwoDayProbe:EMChart', 'Missing MATLAB Function chart at %s', fnBlock);
    chart.Script = sprintf([ ...
        'function y = fcn(u, ProbeUseD2_%s, ProbeD2Plan_%s)\n' ...
        '    u1 = reshape(double(u), 1, 24);\n' ...
        '    if ProbeUseD2_%s ~= 0\n' ...
        '        u2 = reshape(double(ProbeD2Plan_%s), 1, 24);\n' ...
        '    else\n' ...
        '        u2 = u1;\n' ...
        '    end\n' ...
        '    y = repelem([u1, u2], 60);\n' ...
        'end\n'], agentName, agentName, agentName, agentName);

    addOrUpdateChartParam(chart, ['ProbeUseD2_' agentName], '[1 1]');
    addOrUpdateChartParam(chart, ['ProbeD2Plan_' agentName], '[1 24]');
    dispatchTables{end+1} = regexprep(block, '\s+', ' '); %#ok<AGROW>
end
assert(numel(dispatchTables) == 13, 'TwoDayProbe:DispatchCount', 'Expected 13 dispatch tables, found %d.', numel(dispatchTables));

% 3. Expand hourly DayClosed_* and DayGate_* breakpoints to 48 hours (0:3600:169200)
for k = 1:numel(cfg.components)
    p = cfg.components(k);
    agent = [model '/' p.agent];
    physics = [agent '/Physics'];
    set_param([agent '/DayClosed_' p.id], 'BreakpointsForDimension1', '0:3600:169200');
    set_param([physics '/DayGate_' p.id], 'BreakpointsForDimension1', '0:3600:169200');
end

% 4. Remove 20000-sample cap on all time-series ToWorkspace logs so 48h+consensus never truncates
tws = find_system(model, 'LookUnderMasks', 'all', 'BlockType', 'ToWorkspace');
for k = 1:numel(tws)
    varName = get_param(tws{k}, 'VariableName');
    if startsWith(varName, 'DayDispatch_DESD')
        continue; % Keep final [1x24] converged dispatch vector as single snapshot
    end
    set_param(tws{k}, 'MaxDataPoints', 'inf');
end

% 5. Add passive taps for Grid/Slack Bus current and Controller internal Transfer Fcn states
psConv = find_system(model, 'SearchDepth', 1, 'MaskType', 'PS-Simulink Converter');
if isscalar(psConv)
    psPorts = get_param(psConv{1}, 'PortHandles');
    addProbeTap(model, psPorts.Outport(1), 'DayGridCurrentA', 60, [850 40 1020 70]);
end
desdLoop = [model '/DESDAgent1/Control Layer/Break Alg Loop3'];
if getSimulinkBlockHandle(desdLoop) ~= -1
    lpPorts = get_param(desdLoop, 'PortHandles');
    addProbeTap([model '/DESDAgent1/Control Layer'], lpPorts.Outport(1), 'DayCtrlState_DESD1', 60, [740 310 910 340]);
end
hospLoop = [model '/LoadAgent2/Physics/Break Alg Loop3'];
if getSimulinkBlockHandle(hospLoop) ~= -1
    hpPorts = get_param(hospLoop, 'PortHandles');
    addProbeTap([model '/LoadAgent2/Physics'], hpPorts.Outport(1), 'DayCtrlState_Hospital', 60, [740 310 910 340]);
end

% 6. Append two-day workspace overrides to InitFcn
set_param(model, 'InitFcn', sprintf('initAgents_f; apply_latest_v2_day(''%s''); apply_two_day_overrides(''%s'');', model, model));
evalin('base', sprintf('initAgents_f; apply_latest_v2_day(''%s''); apply_two_day_overrides(''%s'');', model, model));
set_param(model, 'SimulationCommand', 'update');
save_system(model);

dispatchDesc = '24-hour native consensus plan repeated on D2 for non-overridden agents';
if strcmp(variant, 'B_reopt')
    dispatchDesc = 'Day 1 and Day 2 each solved by native multi-agent consensus (with D1 end SOC -> D2 E_init), executed in one 48h continuous electrical simulation';
elseif strcmp(variant, 'D')
    dispatchDesc = 'Non-default D1 terminal SOC targets [35,62,40,58]% + Hospital switch isolated across midnight (D1 23:00 - D2 00:59)';
end

receipt = struct( ...
    'variant', variant, ...
    'job_folder', folder, ...
    'reference_folder', reference, ...
    'sim_entry', 'sim(Simulink.SimulationInput(''simulator_uncertainty''))', ...
    'dispatch_mode', dispatchDesc, ...
    'solver', get_param(model, 'Solver'), ...
    'stop_blocks_updated', {{[model '/DayEnd'], regexprep(nativeStopConst, '\s+', ' ')}}, ...
    'dispatch_tables_count', numel(dispatchTables), ...
    'hospital_forecast_W', [day1.Load_profile(2, :); day2.Load_profile(2, :)], ...
    'hospital_closed_48h', compOverrides.Hospital.closed, ...
    'hospital_gate_48h', compOverrides.Hospital.gate, ...
    'override_E_target_Wh', overrideETarget, ...
    'd2_reoptimization', d2ReoptReceipt);

started = tic;
if isfield(options,'frozenProfileJob')
    receipt.profile_job_id=inputs.job_id;
    receipt.profile_inputs=inputs.days;
end
simOut = sim(Simulink.SimulationInput(model));
receipt.elapsedSeconds = toc(started);

save(fullfile(folder, 'simulation_output.mat'), 'simOut', 'receipt', '-v7.3');
receipt = verify_two_day_probe(folder, simOut, receipt);
end

function d2Receipt = solveDay2Consensus(reference, solveDir, day2Data, d1EndSocPct, agentNames)
% Run native Simulink consensus for Day 2 with Day 1's actual ending SOC as E_init,
% stopping immediately after readiness (120 s effective) to extract all 13 Result_<Agent> [1x24] vectors.
model = 'simulator_uncertainty';
mkdir(solveDir);
copyfile(fullfile(reference, [model '.slx']), solveDir);
copyfile(fullfile(reference, '*.m'), solveDir);
copyfile(fullfile(reference, 'Output'), fullfile(solveDir, 'Output'));
copyfile(fullfile(reference, 'Resources'), fullfile(solveDir, 'Resources'));
copyfile(fullfile(reference, 'compiled.json'), solveDir);

forecastPath = fullfile(solveDir, 'Output', 'forecasted_data_1h.mat');
save(forecastPath, '-struct', 'day2Data');

% Update compiled.json in solveDir to use d1EndSocPct with relaxed initial_soc check
cfg = jsondecode(fileread(fullfile(solveDir, 'compiled.json')));
cap = reshape(double(cfg.storage_initialization.E_capacity_Wh), 1, 4);
cfg.storage_initialization.soc_percent = d1EndSocPct;
cfg.storage_initialization.E_init_Wh = d1EndSocPct / 100 .* cap;
writelines(string(jsonencode(cfg, 'PrettyPrint', true)), fullfile(solveDir, 'compiled.json'));

% Relax fixed-50% start assertion in solveDir's local apply_initial_soc.m copy
initSocFile = fullfile(solveDir, 'apply_initial_soc.m');
txt = fileread(initSocFile);
txt = strrep(txt, '&& all(s.soc_percent==50)', '');
writelines(string(txt), initSocFile);

old = pwd;
cd(solveDir);
c = onCleanup(@() cleanupSubSolve(model, old));
load_system(fullfile(solveDir, [model '.slx']));
ws = get_param(model, 'ModelWorkspace');
assignin(ws, 'DayJobConfiguration', struct( ...
    'compiled_file', fullfile(solveDir, 'compiled.json'), ...
    'output_dir', solveDir, ...
    'forecast_file', forecastPath));

% Stop 60 seconds after readiness once all 13 Result_<Agent> schedules are latched
set_param([model '/DayEnd'], 'Value', '60');
for idx = 1:numel(agentNames)
    ag = agentNames{idx};
    dsRead = find_system([model '/' ag], 'LookUnderMasks', 'all', 'BlockType', 'DataStoreRead');
    % Tap Result_<Agent> directly from base or Intelligence output
    if strcmp(ag, 'GenAgent1')
        sub = [model '/GenAgent1/Infrastructure'];
    elseif startsWith(ag, 'DESDAgent')
        sub = [model '/' ag '/Control Layer'];
    else
        sub = [model '/' ag '/Physics'];
    end
    reads = find_system(sub, 'SearchDepth', 1, 'BlockType', 'DataStoreRead');
    assert(isscalar(reads), 'TwoDayProbe:DSRead', 'Expected DataStoreRead in %s', sub);
    rp = get_param(reads{1}, 'PortHandles');
    addProbeTap(sub, rp.Outport(1), ['SolvedPlan_' ag], 60, [650 80 820 110]);
    set_param([sub '/SolvedPlan_' ag '_Log'], 'MaxDataPoints', '1');
end
save_system(model);
t0 = tic;
out = sim(Simulink.SimulationInput(model));
solveElapsed = toc(t0);
status = out.get('DayScheduleStatus');
assert(double(status.Data(end)) == 1, 'TwoDayProbe:D2Consensus', 'Day 2 consensus did not converge.');
plans = zeros(numel(agentNames), 24);
for idx = 1:numel(agentNames)
    sig = out.get(['SolvedPlan_' agentNames{idx}]);
    plans(idx, :) = reshape(double(sig.Data), 1, 24);
end
d2Receipt = struct('executed', true, 'elapsedSeconds', solveElapsed, ...
    'd2_initial_soc_percent', d1EndSocPct, 'plans', plans);
end

function cleanupSubSolve(model, oldDir)
if bdIsLoaded(model), close_system(model, 0); end
cd(oldDir);
end

function idx = matchAgentIndex(blockPath, agentNames)
idx = 0;
for k = 1:numel(agentNames)
    if startsWith(blockPath, ['simulator_uncertainty/' agentNames{k} '/'])
        idx = k;
        return;
    end
end
error('TwoDayProbe:AgentMatch', 'Could not match agent for block %s', blockPath);
end

function addOrUpdateChartParam(chart, paramName, sizeExpr)
existing = chart.find('-isa', 'Stateflow.Data', 'Name', paramName);
if isempty(existing)
    d = Stateflow.Data(chart);
    d.Name = paramName;
else
    d = existing(1);
end
d.Scope = 'Parameter';
d.Props.Array.Size = sizeExpr;
end

function addProbeTap(parent, sourcePort, varName, sampleTime, pos)
blockPath = [parent '/' varName '_Log'];
if getSimulinkBlockHandle(blockPath) ~= -1
    return;
end
add_block('simulink/Sinks/To Workspace', blockPath, ...
    'VariableName', varName, ...
    'SaveFormat', 'Timeseries', ...
    'MaxDataPoints', 'inf', ...
    'SampleTime', num2str(sampleTime), ...
    'Position', pos);
p = get_param(blockPath, 'PortHandles');
add_line(parent, sourcePort, p.Inport(1), 'autorouting', 'on');
end

function writeOverridesScript(scriptPath)
lines = [
    "function apply_two_day_overrides(mdl)"
    "% Runs inside InitFcn after initAgents_f and apply_latest_v2_day."
    "ws = get_param(mdl, 'ModelWorkspace');"
    "job = getVariable(ws, 'DayJobConfiguration');"
    "p = load(fullfile(job.output_dir, 'probe_config.mat'));"
    ""
    "% Extend 24h uncertainty time/tables to 48h (2880 minutes)"
    "assignin('base', 'Uncertainty_Time', 0:60:172740);"
    "for name = {'PV_Error_Norm_Sim', 'WT_Error_Norm_Sim', 'Load_Error_Norm_Sim'}"
    "    v = evalin('base', name{1});"
    "    assignin('base', name{1}, [v, v]);"
    "end"
    ""
    "% Assign 48-hour gate and switch vectors"
    "compIds = fieldnames(p.components);"
    "for k = 1:numel(compIds)"
    "    id = compIds{k};"
    "    assignin('base', ['DayClosed_' id], reshape(double(p.components.(id).closed), 1, 48));"
    "    assignin('base', ['DayGate_' id], reshape(double(p.components.(id).gate), 1, 48));"
    "end"
    ""
    "% Assign Day 2 dispatch overrides for all 13 agents"
    "for k = 1:numel(p.agent_names)"
    "    ag = p.agent_names{k};"
    "    assignin('base', ['ProbeUseD2_' ag], double(p.use_d2_override(k)));"
    "    assignin('base', ['ProbeD2Plan_' ag], reshape(double(p.d2_plans(k, :)), 1, 24));"
    "end"
    ""
    "% Optional non-default terminal SOC target for midnight boundary reset detection"
    "if ~isempty(p.override_E_target_Wh)"
    "    assignin('base', 'E_target', reshape(double(p.override_E_target_Wh), 1, 4));"
    "end"
    "end"
];
writelines(lines, scriptPath);
end

function restoreModel(model, oldDir, oldPath)
if bdIsLoaded(model), close_system(model, 0); end
cd(oldDir);
path(oldPath);
end
