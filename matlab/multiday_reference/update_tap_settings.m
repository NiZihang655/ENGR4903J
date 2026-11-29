function update_tap_settings()
%UPDATE_TAP_SETTINGS Set MaxDataPoints=1440 and SaveFormat=Array on every tap
%
% Updates every existing *_ToWorkspace block under Scopes (Power_*,
% SOCMonitorDESD*, VScopeFrom_DESD*, IScopeFrom_*) to:
%   - Limit data points to last: 1440  (24h x 60 samples/hour, matching
%     initAgents_f.m's own Uncertainty_Time granularity)
%   - Save format: Array
%
% This does NOT re-wire anything -- it only edits parameters on the taps
% that add_power_soc_taps.m / add_desd_voltage_taps.m / add_current_taps.m
% already created. Run this AFTER those, any time you want to change the
% settings on taps that already exist.
%
% IMPORTANT: switching SOC/voltage/current taps to 'Array' means they lose
% their own per-sample time vectors (previously exact, via 'Structure With
% Time'). After re-exporting with these settings, verify the resulting
% 1440-length arrays actually correspond to a clean, consistent sample
% rate across the real 24-hour tail window before trusting them --
% sim_adapter.py's resampling logic will need to be revisited once that's
% confirmed, since it currently expects either a real time vector or an
% approximate one, not a fixed-count array with an assumed rate.
%
% Written as a function for the same clearvars-in-base-workspace reason
% as the other scripts in this set.

model = 'simulator_uncertainty';
load_system(model);
scopes_subsystem = [model '/Scopes'];

prefixes = {'Power_', 'SOCMonitorDESD', 'VScopeFrom_DESD', 'IScopeFrom_'};

all_taps = find_system(scopes_subsystem, 'SearchDepth', 1, 'BlockType', 'ToWorkspace');

updated_count = 0;
for i = 1:numel(all_taps)
    block = all_taps{i};
    var_name = get_param(block, 'VariableName');

    matches_target = false;
    for p = 1:numel(prefixes)
        if startsWith(var_name, prefixes{p})
            matches_target = true;
            break;
        end
    end
    if ~matches_target
        continue;
    end

    set_param(block, 'MaxDataPoints', '1440');
    set_param(block, 'SaveFormat', 'Array');
    fprintf('  Updated: %s (variable "%s") -> MaxDataPoints=1440, SaveFormat=Array\n', ...
        block, var_name);
    updated_count = updated_count + 1;
end

save_system(model);
fprintf('Updated %d/%d taps; %s saved.\n', updated_count, numel(all_taps), model);

if updated_count == 0
    warning('update_tap_settings:NoneUpdated', ...
        ['No matching taps were found under %s. Make sure add_power_soc_taps.m, ' ...
         'add_desd_voltage_taps.m, and/or add_current_taps.m have been run first.'], ...
        scopes_subsystem);
end

end % update_tap_settings