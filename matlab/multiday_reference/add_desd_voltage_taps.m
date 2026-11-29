function add_desd_voltage_taps()
%ADD_DESD_VOLTAGE_TAPS Tap VScopeFrom_DESD1..4 for real DESD pack voltage
%
% These signals already exist in the model (visible in the Voltage Scope
% subsystem) but were never tapped -- mapping.py's OLED voltage-byte-split
% has been running on a hardcoded 380V placeholder until now.
%
% This is a PARALLEL tap (like Power_*/SOC), not a series one -- no wires
% get broken, unlike the branch-current sensor idea that was ultimately
% skipped in favor of keeping the node-injection heuristic for feeders.
%
% RUN ONCE (saves the model), then re-run run_and_export.m to pull the
% data. Written as a function for the same clearvars-in-base-workspace
% reason as the other scripts in this set.

model = 'simulator_uncertainty';
load_system(model);
scopes_subsystem = [model '/Scopes'];

desd_voltage_names = {'VScopeFrom_DESD1', 'VScopeFrom_DESD2', ...
                       'VScopeFrom_DESD3', 'VScopeFrom_DESD4'};

y = 800;  % offset well clear of the existing Power_*/SOC taps' Y range
for i = 1:numel(desd_voltage_names)
    name = desd_voltage_names{i};
    blocks = find_system(scopes_subsystem, 'SearchDepth', 1, 'Name', name);
    if isempty(blocks)
        warning('add_desd_voltage_taps:BlockNotFound', ...
            'Could not find block "%s" under %s -- check its exact location via Ctrl+F.', ...
            name, scopes_subsystem);
        continue;
    end
    addToWorkspaceTap(scopes_subsystem, blocks{1}, 1, name, ...
        [1600 y 1600+120 y+30], 'Structure With Time');
    y = y + 45;
end

save_system(model);
fprintf('DESD voltage taps added and %s saved.\n', model);

end % add_desd_voltage_taps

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