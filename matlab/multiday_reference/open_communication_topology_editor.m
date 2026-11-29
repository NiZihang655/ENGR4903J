function figure_handle = open_communication_topology_editor(model, varargin)
%OPEN_COMMUNICATION_TOPOLOGY_EDITOR Interactive binary communication graph.

if nargin < 1 || isempty(model)
    model = 'simulator_uncertainty';
end
model = char(model);
parser = inputParser;
parser.addParameter('Visible', 'on', @(value) any(strcmp(value, {'on', 'off'})));
parser.parse(varargin{:});

tag = ['MicrogridTopologyEditor_' matlab.lang.makeValidName(model)];
existing = findall(groot, 'Type', 'figure', 'Tag', tag);
if ~isempty(existing) && isvalid(existing(1))
    figure(existing(1));
    figure_handle = existing(1);
    return;
end

[adjacency, active, names, raw_adjacency] = ...
    microgrid_topology_config('read', model);

figure_handle = uifigure( ...
    'Name', 'Microgrid Communication Topology Editor', ...
    'Tag', tag, 'Position', [120 80 1050 760], ...
    'Visible', parser.Results.Visible, ...
    'CloseRequestFcn', @(source, ~) delete(source));

axes_handle = uiaxes(figure_handle, 'Position', [25 75 800 590]);
axes_handle.XLim = [-1.22 1.22];
axes_handle.YLim = [-1.18 1.18];
axes_handle.DataAspectRatio = [1 1 1];
axes_handle.XTick = [];
axes_handle.YTick = [];
axes_handle.Box = 'on';
axes_handle.Color = [0.98 0.98 0.98];
axes_handle.Toolbar.Visible = 'off';
disableDefaultInteractivity(axes_handle);
axes_handle.ButtonDownFcn = @(~, ~) clearSelection(figure_handle);

uilabel(figure_handle, ...
    'Text', '连续点击两个蓝色 Agent 可建立或删除无向通信边', ...
    'FontSize', 15, 'FontWeight', 'bold', ...
    'Position', [35 725 760 25]);
uilabel(figure_handle, ...
    'Text', '蓝色：接入  灰色：退出  绿色：有效边  灰色虚线：退出节点的已保存边', ...
    'Position', [35 696 760 22]);

button_x = 850;
uibutton(figure_handle, 'push', 'Text', '活跃节点全连接', ...
    'Position', [button_x 625 165 36], ...
    'ButtonPushedFcn', @(~, ~) applyPreset(figure_handle, 'complete'));
uibutton(figure_handle, 'push', 'Text', '活跃节点环形', ...
    'Position', [button_x 575 165 36], ...
    'ButtonPushedFcn', @(~, ~) applyPreset(figure_handle, 'ring'));
uibutton(figure_handle, 'push', 'Text', '清空活跃边', ...
    'Position', [button_x 525 165 36], ...
    'ButtonPushedFcn', @(~, ~) applyPreset(figure_handle, 'clear'));

apply_button = uibutton(figure_handle, 'push', 'Text', '应用到模型', ...
    'FontWeight', 'bold', 'Position', [button_x 165 165 42], ...
    'ButtonPushedFcn', @(~, ~) applyTopology(figure_handle));
uibutton(figure_handle, 'push', 'Text', '取消', ...
    'Position', [button_x 110 165 38], ...
    'ButtonPushedFcn', @(~, ~) delete(figure_handle));

status_label = uilabel(figure_handle, ...
    'Text', '未修改。', 'WordWrap', 'on', ...
    'Position', [835 235 195 170], ...
    'VerticalAlignment', 'top');

state.model = model;
state.axes = axes_handle;
state.adjacency = adjacency;
state.active = active;
state.names = names;
state.selected = [];
state.unreachable = [];
state.status = status_label;
state.apply_button = apply_button;
state.dirty = false;
state.positions = nodePositions();
figure_handle.UserData = state;

if any(raw_adjacency(:) ~= adjacency(:))
    setStatus(figure_handle, ...
        '检测到加权边；当前按“权重大于零即连接”显示。只有应用后才转换为二值。', ...
        [0.75 0.45 0]);
end
if ~strcmp(get_param(model, 'SimulationStatus'), 'stopped')
    state = figure_handle.UserData;
    state.apply_button.Enable = 'off';
    figure_handle.UserData = state;
    setStatus(figure_handle, '仿真运行期间不能应用拓扑，请先停止仿真。', [0.8 0 0]);
end

redraw(figure_handle);
end

function positions = nodePositions()
angles = pi/2 - (0:12) * 2*pi/13;
positions = [cos(angles(:)) sin(angles(:))];
end

function redraw(figure_handle)
if ~isvalid(figure_handle)
    return;
end
state = figure_handle.UserData;
axes_handle = state.axes;
delete(findall(axes_handle, 'Tag', 'TopologyGraphic'));
hold(axes_handle, 'on');

for first = 1:12
    for second = first+1:13
        if state.adjacency(first, second) == 0
            continue;
        end
        coordinates = state.positions([first second], :);
        if state.active(first) && state.active(second)
            line_color = [0.05 0.62 0.24];
            line_style = '-';
            line_width = 2.0;
        else
            line_color = [0.65 0.65 0.65];
            line_style = '--';
            line_width = 1.0;
        end
        line(axes_handle, coordinates(:,1), coordinates(:,2), ...
            'Color', line_color, 'LineStyle', line_style, ...
            'LineWidth', line_width, 'HitTest', 'off', ...
            'Tag', 'TopologyGraphic');
    end
end

for idx = 1:13
    if ~state.active(idx)
        fill_color = [0.68 0.68 0.68];
        edge_color = [0.4 0.4 0.4];
    elseif any(state.unreachable == idx)
        fill_color = [0.93 0.25 0.22];
        edge_color = [0.65 0 0];
    else
        fill_color = [0.16 0.48 0.88];
        edge_color = [0.03 0.2 0.5];
    end
    if isequal(state.selected, idx)
        edge_color = [1 0.65 0];
        line_width = 4;
    else
        line_width = 1.5;
    end
    scatter(axes_handle, state.positions(idx,1), state.positions(idx,2), ...
        900, fill_color, 'filled', 'MarkerEdgeColor', edge_color, ...
        'LineWidth', line_width, 'Tag', 'TopologyGraphic', ...
        'ButtonDownFcn', @(~, ~) nodeClicked(figure_handle, idx));
    text(axes_handle, state.positions(idx,1), state.positions(idx,2), ...
        sprintf('%d\n%s', idx, state.names{idx}), ...
        'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle', ...
        'FontWeight', 'bold', 'Color', [1 1 1], ...
        'HitTest', 'off', 'Tag', 'TopologyGraphic');
end

active_edges = nnz(triu(state.adjacency .* (state.active.' * state.active), 1));
title(axes_handle, sprintf('当前有效通信边：%d', active_edges));
hold(axes_handle, 'off');
end

function nodeClicked(figure_handle, node_index)
state = figure_handle.UserData;
state.unreachable = [];
if ~state.active(node_index)
    state.selected = [];
    figure_handle.UserData = state;
    setStatus(figure_handle, ...
        sprintf('%s 当前未接入；请先在 Microgrid Configuration 中启用。', ...
        state.names{node_index}), [0.45 0.45 0.45]);
    redraw(figure_handle);
    return;
end

if isempty(state.selected)
    state.selected = node_index;
    figure_handle.UserData = state;
    setStatus(figure_handle, ...
        sprintf('已选择 %s，请点击第二个活跃 Agent。', state.names{node_index}), ...
        [0.1 0.35 0.75]);
elseif state.selected == node_index
    state.selected = [];
    figure_handle.UserData = state;
    setStatus(figure_handle, '已取消节点选择。', [0.3 0.3 0.3]);
else
    first = state.selected;
    second = node_index;
    new_value = 1 - state.adjacency(first, second);
    state.adjacency(first, second) = new_value;
    state.adjacency(second, first) = new_value;
    state.selected = [];
    state.dirty = true;
    figure_handle.UserData = state;
    if new_value == 1
        action_text = '已建立';
    else
        action_text = '已删除';
    end
    setStatus(figure_handle, ...
        sprintf('%s %s ↔ %s。尚未应用。', action_text, ...
        state.names{first}, state.names{second}), [0.1 0.45 0.15]);
end
redraw(figure_handle);
end

function clearSelection(figure_handle)
state = figure_handle.UserData;
state.selected = [];
state.unreachable = [];
figure_handle.UserData = state;
setStatus(figure_handle, '已取消节点选择。', [0.3 0.3 0.3]);
redraw(figure_handle);
end

function applyPreset(figure_handle, preset_name)
state = figure_handle.UserData;
state.adjacency = microgrid_topology_config( ...
    'preset', state.model, preset_name, state.adjacency, state.active);
state.selected = [];
state.unreachable = [];
state.dirty = true;
figure_handle.UserData = state;
setStatus(figure_handle, '预设已载入，点击“应用到模型”后生效。', [0.1 0.35 0.75]);
redraw(figure_handle);
end

function applyTopology(figure_handle)
state = figure_handle.UserData;
try
    [success, message, unreachable] = microgrid_topology_config( ...
        'apply', state.model, state.adjacency);
catch error_info
    success = false;
    message = error_info.message;
    unreachable = [];
end

if success
    state.dirty = false;
    state.unreachable = [];
    figure_handle.UserData = state;
    setStatus(figure_handle, ...
        '拓扑已应用。请保存 Simulink 模型以永久保留配置。', [0.05 0.55 0.12]);
else
    state.unreachable = unreachable;
    figure_handle.UserData = state;
    setStatus(figure_handle, message, [0.82 0.05 0.05]);
end
redraw(figure_handle);
end

function setStatus(figure_handle, message, color)
if ~isvalid(figure_handle)
    return;
end
state = figure_handle.UserData;
state.status.Text = message;
state.status.FontColor = color;
figure_handle.UserData = state;
end
