function varargout = microgrid_topology_config(action, model, varargin)
%MICROGRID_TOPOLOGY_CONFIG Read, validate, apply, and draw communication topology.

if nargin < 2 || isempty(model)
    model = 'simulator_uncertainty';
end
model = char(model);
action = lower(char(action));

switch action
    case 'read'
        [adjacency, active, names, raw_adjacency] = readConfiguration(model);
        varargout = {adjacency, active, names, raw_adjacency};

    case 'validate'
        adjacency = normalizeAdjacency(varargin{1});
        active = double(logical(varargin{2}));
        names = agentNames();
        if numel(varargin) >= 3 && ~isempty(varargin{3})
            names = varargin{3};
        end
        [valid, message, unreachable] = validateActiveGraph(adjacency, active, names);
        varargout = {valid, message, unreachable};

    case 'apply'
        assertModelStopped(model);
        adjacency = normalizeAdjacency(varargin{1});
        [~, active, names] = readConfiguration(model);
        [valid, message, unreachable] = validateActiveGraph(adjacency, active, names);
        if ~valid
            varargout = {false, message, unreachable};
            return;
        end
        config_block = [model '/Microgrid_Configuration'];
        set_param(config_block, 'AdjacencyConfig', mat2str(adjacency));
        refreshIcon(model);
        set_param(model, 'Dirty', 'on');
        varargout = {true, 'Topology applied. Save the model to keep it.', []};

    case 'preset'
        preset_name = lower(char(varargin{1}));
        adjacency = normalizeAdjacency(varargin{2});
        active = double(logical(varargin{3}));
        adjacency = makePreset(adjacency, active, preset_name);
        varargout = {adjacency};

    case 'refresh'
        refreshIcon(model);

    otherwise
        error('Microgrid:UnknownTopologyAction', ...
            'Unknown topology configuration action: %s.', action);
end
end

function [adjacency, active, names, raw_adjacency] = readConfiguration(model)
config_block = [model '/Microgrid_Configuration'];
if getSimulinkBlockHandle(config_block) == -1
    error('Microgrid:MissingConfigurationBlock', ...
        'Cannot find %s.', config_block);
end

names = agentNames();
parameter_names = strcat('Enable_', names);
active = zeros(1, numel(names));
for idx = 1:numel(names)
    active(idx) = strcmp(get_param(config_block, parameter_names{idx}), 'on');
end

expression = get_param(config_block, 'AdjacencyConfig');
try
    raw_adjacency = eval(expression);
catch error_info
    error('Microgrid:InvalidAdjacencyExpression', ...
        'Cannot read the saved topology: %s', error_info.message);
end
if ~isnumeric(raw_adjacency) || ~isreal(raw_adjacency) || ...
        ~isequal(size(raw_adjacency), [13 13]) || any(~isfinite(raw_adjacency), 'all')
    error('Microgrid:InvalidSavedTopology', ...
        'The saved adjacency configuration must be a finite real 13-by-13 matrix.');
end
adjacency = normalizeAdjacency(raw_adjacency);
end

function adjacency = normalizeAdjacency(adjacency)
if ~isnumeric(adjacency) || ~isreal(adjacency) || ...
        ~isequal(size(adjacency), [13 13]) || any(~isfinite(adjacency), 'all')
    error('Microgrid:InvalidTopologyEditorData', ...
        'The topology editor requires a finite real 13-by-13 matrix.');
end
adjacency = double((adjacency > 0) | (adjacency.' > 0));
adjacency(1:14:end) = 0;
end

function [valid, message, unreachable] = validateActiveGraph(adjacency, active, names)
valid = false;
unreachable = [];

if ~isequal(size(active), [1 13]) || ~all(active == 0 | active == 1)
    message = 'Component access state must contain 13 logical values.';
    return;
end
active_indices = find(active ~= 0);
if isempty(active_indices)
    message = 'At least one component must be connected.';
    return;
end
if isscalar(active_indices)
    valid = true;
    message = 'The single active component is trivially connected.';
    return;
end

active_graph = adjacency(active_indices, active_indices) ~= 0;
visited = false(1, numel(active_indices));
visited(1) = true;
pending = 1;
while ~isempty(pending)
    current = pending(1);
    pending(1) = [];
    neighbors = find(active_graph(current, :) & ~visited);
    visited(neighbors) = true;
    pending = [pending neighbors]; %#ok<AGROW>
end

if all(visited)
    valid = true;
    message = 'All active components are connected.';
else
    unreachable = active_indices(~visited);
    message = sprintf('Active graph is disconnected. Unreachable: %s.', ...
        strjoin(names(unreachable), ', '));
end
end

function adjacency = makePreset(adjacency, active, preset_name)
indices = find(active ~= 0);
switch preset_name
    case 'complete'
        adjacency(indices, indices) = 1;
        adjacency(1:14:end) = 0;
    case 'ring'
        adjacency(indices, indices) = 0;
        if numel(indices) == 2
            adjacency(indices(1), indices(2)) = 1;
            adjacency(indices(2), indices(1)) = 1;
        elseif numel(indices) > 2
            for idx = 1:numel(indices)
                first = indices(idx);
                second = indices(mod(idx, numel(indices)) + 1);
                adjacency(first, second) = 1;
                adjacency(second, first) = 1;
            end
        end
    case 'clear'
        adjacency(indices, indices) = 0;
    otherwise
        error('Microgrid:UnknownTopologyPreset', 'Unknown preset: %s.', preset_name);
end
adjacency = normalizeAdjacency(adjacency);
end

function assertModelStopped(model)
status = get_param(model, 'SimulationStatus');
if ~strcmp(status, 'stopped')
    error('Microgrid:TopologyEditWhileRunning', ...
        'Stop the simulation before applying communication topology changes.');
end
end

function refreshIcon(model)
editor_block = [model '/Communication_Topology_Editor'];
if getSimulinkBlockHandle(editor_block) == -1
    return;
end
[adjacency, active, names] = readConfiguration(model);
mask = Simulink.Mask.get(editor_block);
if isempty(mask)
    mask = Simulink.Mask.create(editor_block);
end
mask.Display = buildIconCommands(adjacency, active, names);
end

function commands = buildIconCommands(adjacency, active, names)
angles = pi/2 - (0:12) * 2*pi/13;
x = 0.5 + 0.39 * cos(angles);
y = 0.48 + 0.36 * sin(angles);
commands = "color('white'); plot([0 1],[0 1]);";

for first = 1:12
    for second = first+1:13
        if adjacency(first, second) == 0
            continue;
        end
        if active(first) && active(second)
            commands = commands + sprintf(" color('green'); plot([%.4f %.4f],[%.4f %.4f]);", ...
                x(first), x(second), y(first), y(second));
        else
            commands = commands + dashedIconLine(x(first), y(first), x(second), y(second));
        end
    end
end

circle_angles = linspace(0, 2*pi, 14);
for idx = 1:13
    if active(idx)
        commands = commands + " color('blue');";
    else
        commands = commands + " color('gray');";
    end
    circle_x = x(idx) + 0.026 * cos(circle_angles);
    circle_y = y(idx) + 0.026 * sin(circle_angles);
    commands = commands + sprintf(" plot(%s,%s);", mat2str(circle_x, 4), mat2str(circle_y, 4));
    commands = commands + sprintf(" text(%.4f,%.4f,'%s','horizontalAlignment','center');", ...
        x(idx), y(idx), names{idx});
end

active_edges = nnz(triu(adjacency .* (active.' * active), 1));
commands = commands + sprintf( ...
    " color('black'); text(0.5,0.96,'Communication Topology (%d active edges)','horizontalAlignment','center');", ...
    active_edges);
commands = char(commands);
end

function command = dashedIconLine(x1, y1, x2, y2)
command = " color('gray');";
for segment = 0:2:8
    t1 = segment / 10;
    t2 = (segment + 1) / 10;
    command = command + sprintf(" plot([%.4f %.4f],[%.4f %.4f]);", ...
        x1 + (x2-x1)*t1, x1 + (x2-x1)*t2, ...
        y1 + (y2-y1)*t1, y1 + (y2-y1)*t2);
end
end

function names = agentNames()
names = { ...
    'PV1', 'Load1', 'Gen1', 'WT1', 'Load2', 'DESD1', 'DESD2', ...
    'Gen2', 'Load3', 'DESD3', 'PV2', 'DESD4', 'Load4'};
end
