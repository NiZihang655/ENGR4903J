function run_and_export(out_file)
%RUN_AND_EXPORT Run the model and export tapped Power_*/SOC/voltage/current signals to .mat
%
% Run this every time you want a fresh results file. Assumes
% add_power_soc_taps.m, add_desd_voltage_taps.m, add_current_taps.m, and
% update_tap_settings.m have already been run (the To Workspace blocks and
% their MaxDataPoints=1440 / SaveFormat=Array settings are saved into
% simulator_uncertainty.slx, not re-applied here).
%
% Every tap is expected to come back as a plain [1440x1] array (1440 =
% 24 hours x 60 samples/hour, matching initAgents_f.m's own
% Uncertainty_Time cadence) -- this function checks that length
% immediately after the run and warns if any signal doesn't match, so a
% mismatch is caught here rather than silently producing wrong hourly
% values three steps downstream in sim_adapter.py.
%
% Usage:
%   run_and_export                   % writes results_day1.mat
%   run_and_export('results_day2.mat')
%
% Written as a FUNCTION (not a script) for the same reason as
% add_power_soc_taps.m: initAgents_f.m's top-level `clearvars;` runs in
% the base workspace during sim() and would wipe out script-level
% variables if this weren't a function with its own private workspace.

EXPECTED_SAMPLES = 1440;

if nargin < 1
    out_file = '../mat_files/results_day5.mat';
end

model = 'simulator_uncertainty';
load_system(model);

power_block_names = { ...
    'Power_Gen1', 'Power_Gen2', ...
    'Power_DESD1', 'Power_DESD2', 'Power_DESD3', 'Power_DESD4', ...
    'Power_Load1', 'Power_Load2', 'Power_Load3', 'Power_Load4', ...
    'Power_PV1', 'Power_PV2', 'Power_WT1'};

soc_monitor_names = { ...
    'SOC Monitor DESD1', 'SOC Monitor DESD2', ...
    'SOC Monitor DESD3', 'SOC Monitor DESD4'};

desd_voltage_names = {'VScopeFrom_DESD1', 'VScopeFrom_DESD2', ...
                       'VScopeFrom_DESD3', 'VScopeFrom_DESD4'};

current_signal_names = { ...
    'IScopeFrom_PV1', 'IScopeFrom_PV2', 'IScopeFrom_WT1', ...
    'IScopeFrom_Gen1', 'IScopeFrom_Gen2', ...
    'IScopeFrom_DESD1', 'IScopeFrom_DESD2', 'IScopeFrom_DESD3', 'IScopeFrom_DESD4', ...
    'IScopeFrom_Load1', 'IScopeFrom_Load2', 'IScopeFrom_Load3', 'IScopeFrom_Load4'};

all_var_names = [power_block_names, ...
    cellfun(@matlab.lang.makeValidName, soc_monitor_names, 'UniformOutput', false), ...
    desd_voltage_names, current_signal_names];

% Sanity check: make sure the taps actually exist before running a full
% simulation, so a missing tap fails fast instead of after a 2-minute run.
scopes_subsystem = [model '/Scopes'];
existing_taps = find_system(scopes_subsystem, 'SearchDepth', 1, 'BlockType', 'ToWorkspace');
existing_var_names = cellfun(@(b) get_param(b, 'VariableName'), existing_taps, 'UniformOutput', false);
missing = setdiff(all_var_names, existing_var_names);
if ~isempty(missing)
    error('run_and_export:TapsMissing', ...
        ['These taps are not present in the model: %s.\n' ...
         'Run add_power_soc_taps.m first.'], strjoin(missing, ', '));
end

fprintf('Running %s ...\n', model);
simOut = sim(model);

available_vars = simOut.who;
results = struct();
length_mismatches = {};
for i = 1:numel(all_var_names)
    var_name = all_var_names{i};
    if ~ismember(var_name, available_vars)
        warning('run_and_export:VarMissing', ...
            '"%s" was not produced by this run.', var_name);
        continue;
    end
    value = simOut.get(var_name);
    results.(var_name) = value;

    actual_len = numel(value);
    if actual_len ~= EXPECTED_SAMPLES
        length_mismatches{end+1} = sprintf('%s (%d samples)', var_name, actual_len); %#ok<AGROW>
    end
end

save(out_file, '-struct', 'results');
fprintf('Saved %s with fields:\n', out_file);
disp(fieldnames(results));

if ~isempty(length_mismatches)
    warning('run_and_export:UnexpectedLength', ...
        ['The following signals do NOT have the expected %d samples -- ' ...
         'this means the MaxDataPoints=1440 assumption did not hold for ' ...
         'them. sim_adapter.py will raise a clear error on these rather ' ...
         'than silently miscomputing hourly values, but worth checking ' ...
         'now:\n  %s'], EXPECTED_SAMPLES, strjoin(length_mismatches, '\n  '));
else
    fprintf('All exported signals have exactly %d samples, as expected.\n', EXPECTED_SAMPLES);
end

fprintf(['\nNEXT: spot-check one signal before trusting it, e.g.\n' ...
    '  plot(results.Power_PV1)   %% should look like a rough daily PV shape\n' ...
    '  results.SOCMonitorDESD1(1:5)   %% sanity-check units/magnitude\n']);

end % run_and_export