function add_power_soc_taps()
%ADD_POWER_SOC_TAPS One-time setup: wire Power_*/SOC Monitor taps into the model
%
% Adds a To Workspace block to each of the 13 Power_<Agent> lines feeding
% the Power Scope, and to each of the 4 SOC Monitor DESD blocks' (single,
% bus-typed) output, then saves the model.
%
% RUN THIS ONCE. The taps are written into simulator_uncertainty.slx by
% save_system() at the end, so they persist across future runs -- you do
% NOT need to call this again unless:
%   - the model gets regenerated from scratch by another script (e.g.
%     apply_uncertainty_plan.m rebuilds simulator_uncertainty.slx from
%     simulator.slx and would wipe these taps out), or
%   - you deliberately want to re-wire (safe to re-run; it cleans up any
%     existing taps of the same type before re-adding them).
%
% After this has been run once, use run_and_export.m to actually run the
% simulation and pull results into a .mat file -- that's the one you'll
% run repeatedly, not this one.
%
% Written as a FUNCTION (not a script) because initAgents_f.m -- run
% automatically by the model's init callback, which executes in the base
% workspace -- starts with `clearvars;`. A script sharing the base
% workspace would have its own variables wiped out mid-run; a function's
% private workspace is unaffected.

model = 'simulator_uncertainty';
load_system(model);
scopes_subsystem = [model '/Scopes'];

power_block_names = { ...
    'Power_Gen1', 'Power_Gen2', ...
    'Power_DESD1', 'Power_DESD2', 'Power_DESD3', 'Power_DESD4', ...
    'Power_Load1', 'Power_Load2', 'Power_Load3', 'Power_Load4', ...
    'Power_PV1', 'Power_PV2', 'Power_WT1'};

soc_monitor_names = { ...
    'SOC Monitor DESD1', 'SOC Monitor DESD2', ...
    'SOC Monitor DESD3', 'SOC Monitor DESD4'};

%% Remove any leftover taps from a previous run of this script
% Search by BlockType rather than a name pattern -- more robust against
% naming edge cases left over from an interrupted previous run.
old_taps = find_system(scopes_subsystem, 'SearchDepth', 1, ...
    'BlockType', 'ToWorkspace');
for i = 1:numel(old_taps)
    tap_name = get_param(old_taps{i}, 'Name');
    if endsWith(tap_name, '_ToWorkspace')
        delete_block(old_taps{i});
    end
end

%% Tap each Power_<Agent> product-block output with a To Workspace block
y = 50;
for i = 1:numel(power_block_names)
    name = power_block_names{i};
    blocks = find_system(scopes_subsystem, 'SearchDepth', 1, 'Name', name);
    if isempty(blocks)
        warning('add_power_soc_taps:BlockNotFound', ...
            'Could not find block "%s" -- skipping.', name);
        continue;
    end
    addToWorkspaceTap(scopes_subsystem, blocks{1}, 1, name, [1400 y 1400+120 y+30]);
    y = y + 45;
end

%% Tap each SOC Monitor's single (bus) output
% Earlier inspection showed these blocks have only ONE output port -- the
% "ActualPower_W" / "SOC_percent" labels are bus elements on that one
% port, not separate ports. Use "Structure With Time" so the bus
% hierarchy survives into the workspace.
for i = 1:numel(soc_monitor_names)
    name = soc_monitor_names{i};
    blocks = find_system(scopes_subsystem, 'SearchDepth', 1, 'Name', name);
    if isempty(blocks)
        warning('add_power_soc_taps:BlockNotFound', ...
            'Could not find block "%s" -- skipping.', name);
        continue;
    end
    var_name = matlab.lang.makeValidName(name);
    addToWorkspaceTap(scopes_subsystem, blocks{1}, 1, var_name, ...
        [1400 y 1400+120 y+30], 'Structure With Time');
    y = y + 45;
end

%% Make sure model-level signal logging is on, then save
cs = getActiveConfigSet(model);
set_param(cs, 'SignalLogging', 'on');
set_param(cs, 'SignalLoggingName', 'logsout');

save_system(model);
fprintf('Taps added and %s saved.\n', model);
fprintf('Run run_and_export.m to simulate and export results from now on.\n');

end % add_power_soc_taps

%% Helper: add a To Workspace block tapping an existing block's output port
function addToWorkspaceTap(subsystem, block, port_index, var_name, position, save_format)
    if nargin < 6
        save_format = 'Array';
    end
    port_handles = get_param(block, 'PortHandles');
    if port_index > numel(port_handles.Outport)
        warning('add_power_soc_taps:PortMissing', ...
            'Block "%s" has no output port %d.', block, port_index);
        return;
    end

    block_name = get_param(block, 'Name');
    src_port_str = sprintf('%s/%d', block_name, port_index);

    tw_name = [var_name '_ToWorkspace'];
    tw_block = [subsystem '/' tw_name];

    if getSimulinkBlockHandle(tw_block) ~= -1
        delete_block(tw_block);
    end

    add_block('simulink/Sinks/To Workspace', tw_block, ...
        'VariableName', var_name, ...
        'SaveFormat', save_format, ...
        'Position', position);

    dest_port_handles = get_param(tw_block, 'PortHandles');
    dest_line = get_param(dest_port_handles.Inport(1), 'Line');
    if dest_line ~= -1
        delete_line(dest_line);
    end

    add_line(subsystem, src_port_str, [tw_name '/1'], 'autorouting', 'off');
    fprintf('  Tapped: %s (block "%s", port %d, format "%s")\n', ...
        var_name, block, port_index, save_format);
end