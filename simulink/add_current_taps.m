function add_current_taps()
%ADD_CURRENT_TAPS Tap IScopeFrom_<Node> for all 13 nodes (real current data)
%
% Adds these to give an alternative to the power-based feeder heuristic --
% current is the more electrically rigorous quantity for real branch flow
% (P = V x I; if node voltages differ, power and current rankings can
% disagree). This tap makes the data available for comparison/evaluation;
% it does NOT change mapping.py's logic on its own -- map_feeder still
% uses the power-based injection-difference model until/unless that's
% deliberately changed (see mapping.py's docstring for the reasoning
% behind that decision).
%
% Uses 'Structure With Time' format from the start, unlike the original
% Power_* taps (which used 'Array' and caused real timing headaches --
% see sim_adapter.py's docstring). Each tap here carries its own exact
% time vector, no approximation needed.
%
% RUN ONCE (saves the model), then re-run run_and_export.m to pull the
% data. Written as a function for the same clearvars-in-base-workspace
% reason as the other scripts in this set.

model = 'simulator_uncertainty';
load_system(model);
scopes_subsystem = [model '/Scopes'];

current_signal_names = { ...
    'IScopeFrom_PV1', 'IScopeFrom_PV2', 'IScopeFrom_WT1', ...
    'IScopeFrom_Gen1', 'IScopeFrom_Gen2', ...
    'IScopeFrom_DESD1', 'IScopeFrom_DESD2', 'IScopeFrom_DESD3', 'IScopeFrom_DESD4', ...
    'IScopeFrom_Load1', 'IScopeFrom_Load2', 'IScopeFrom_Load3', 'IScopeFrom_Load4'};

y = 1200;  % offset clear of the existing Power_*/SOC/voltage taps
found_count = 0;
for i = 1:numel(current_signal_names)
    name = current_signal_names{i};
    blocks = find_system(scopes_subsystem, 'SearchDepth', 1, 'Name', name);
    if isempty(blocks)
        warning('add_current_taps:BlockNotFound', ...
            'Could not find block "%s" under %s -- check its exact location via Ctrl+F.', ...
            name, scopes_subsystem);
        continue;
    end
    addToWorkspaceTap(scopes_subsystem, blocks{1}, 1, name, ...
        [1600 y 1600+120 y+30], 'Structure With Time');
    y = y + 45;
    found_count = found_count + 1;
end

save_system(model);
fprintf('%d/%d current taps added; %s saved.\n', found_count, numel(current_signal_names), model);

end % add_current_taps

function addToWorkspaceTap(subsystem, block, port_index, var_name, position, save_format)
    if nargin < 6
        save_format = 'Array';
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
    fprintf('  Tapped: %s (block "%s", port %d)\n', var_name, block, port_index);
end