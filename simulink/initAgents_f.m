clearvars;

%% Input data
% This working copy uses the forecast actually included with the v2 delivery.
% The source's external ../storyline_forecasts file was not supplied.
data = load(fullfile(fileparts(mfilename('fullpath')), 'Output', 'forecasted_data_1h.mat'));

%% Agent locations
Grid = [];
SST = [];
DESD = [6 7 10 12];
PV = [1 11];
WT = [4];
Load = [2 5 9 13];
Gen = [3 8];

N_Grid = numel(Grid);
N_SST = numel(SST);
N_DESD = numel(DESD);
N_PV = numel(PV);
N_WT = numel(WT);
N_Load = numel(Load);
N_Gen = numel(Gen);
N = N_Grid + N_SST + N_DESD + N_PV + N_WT + N_Load + N_Gen;

V_Bus = 500;

%% Communication topology
% Configuration is stored in the masked subsystem and travels with the
% model. A complete/all-enabled fallback supports running this script alone.
config_block = 'simulator_uncertainty/Microgrid_Configuration';
agent_display_names = { ...
    'PV1', 'Load1', 'Gen1', 'WT1', 'Load2', 'DESD1', 'DESD2', ...
    'Gen2', 'Load3', 'DESD3', 'PV2', 'DESD4', 'Load4'};
config_parameter_names = { ...
    'Enable_PV1', 'Enable_Load1', 'Enable_Gen1', 'Enable_WT1', ...
    'Enable_Load2', 'Enable_DESD1', 'Enable_DESD2', 'Enable_Gen2', ...
    'Enable_Load3', 'Enable_DESD3', 'Enable_PV2', 'Enable_DESD4', ...
    'Enable_Load4'};

if bdIsLoaded('simulator_uncertainty') && getSimulinkBlockHandle(config_block) ~= -1
    ActiveAgentMask = zeros(1, N);
    for config_idx = 1:N
        ActiveAgentMask(config_idx) = strcmp( ...
            get_param(config_block, config_parameter_names{config_idx}), 'on');
    end
    adjacency_expression = get_param(config_block, 'AdjacencyConfig');
    try
        AdjacencyConfig = eval(adjacency_expression);
    catch config_error
        error('Microgrid:InvalidAdjacencyExpression', ...
            'Cannot evaluate AdjacencyConfig: %s', config_error.message);
    end
else
    ActiveAgentMask = ones(1, N);
    AdjacencyConfig = ones(N, N) - eye(N);
end

ActiveAgentMask = double(logical(ActiveAgentMask));
validateMicrogridConfiguration(ActiveAgentMask, AdjacencyConfig, agent_display_names);

% Edges to inactive components remain stored but are ignored at run time.
active_selector = diag(ActiveAgentMask);
A = active_selector * AdjacencyConfig * active_selector;
D = diag(sum(A, 2));
L = D - A;

% W is stochastic on the active induced subgraph and zero for inactive rows.
W = zeros(N, N);
active_indices = find(ActiveAgentMask ~= 0);
if isscalar(active_indices)
    W(active_indices, active_indices) = 1;
else
    epsilon = 1 / (max(diag(D(active_indices, active_indices))) + 1);
    W = active_selector - epsilon * L;
end

ScheduleStatusInitial = 0; % 0 running, 1 converged, -1 timeout

%% Time and optimizer settings
t_start = 1;
t_range = 24;
delta_t = 1;
T = t_range / delta_t;
K_MAX = 100000;

eta_Grid = 0.15;
eta_Gen = 0.15;
eta_DESD = 0.15;
eta_lambda = 0.1;
eta_mu1 = 0.02;
eta_mu2 = 0.02;
eta_mu3 = 0.02;

rho1 = 5;
rho2 = 0;
rho3 = 0;

gamma = 1;

%% Forecast uncertainty
% Dashboard controls use these tunable parameters.
Uncertainty_Seed = 1;
uncertainty_stream = RandStream('twister', 'Seed', Uncertainty_Seed);

Uncertainty_Time = 0:60:(T * 3600 - 60);

Uncertainty_Enable = makeUncertaintyParameter(0);
PV_Uncertainty_Enable = makeUncertaintyParameter(1);
WT_Uncertainty_Enable = makeUncertaintyParameter(1);
Load_Uncertainty_Enable = makeUncertaintyParameter(1);

PV_Uncertainty_Level = makeUncertaintyParameter(10);
WT_Uncertainty_Level = makeUncertaintyParameter(15);
Load_Uncertainty_Level = makeUncertaintyParameter(5);

PV_Error_Norm = generateSmoothError(uncertainty_stream, N_PV, T);
WT_Error_Norm = generateSmoothError(uncertainty_stream, N_WT, T);
Load_Error_Norm = generateSmoothError(uncertainty_stream, N_Load, T);

PV_Error_Norm_Sim = repelem(PV_Error_Norm, 1, 60);
WT_Error_Norm_Sim = repelem(WT_Error_Norm, 1, 60);
Load_Error_Norm_Sim = repelem(Load_Error_Norm, 1, 60);

%% Physical limits and cost data
P_Grid_max = 20 * 1000;
P_Grid_min = -P_Grid_max;

E_init = [0.2 0 0.1 0.8] * 1000;
E_max = [12 9 16 10] * 1000;
E_min = [0 0 0 0] * 1000;
P_DESD_max = [3 1.8 4 2] * 1000;
P_DESD_min = -P_DESD_max;

a = [0.0031 0.0017];
b = [1.3333 5];
c = [0 0];
P_Gen_max = [4 6] * 1000;
P_Gen_min = [0 0];

%% Cost switches
Gen_Fuel_cost = 1;

Energy_Trading_cost = 1;

PV_Operation_Maintenance_cost = 1;
PV_unit_operation_maintenance_cost = 1.6;

WT_Operation_Maintenance_cost = 1;
WT_unit_operation_maintenance_cost = 1.6;

DESD_Operation_Maintenance_cost = 0;
DESD_unit_operation_maintenance_cost = 1.6;

Power_Balance_cost = 0;
power_balance_coefficient = 0.015;

PV_Investment_cost = 0;
PV_unit_investment_cost = 159744;

WT_Investment_cost = 0;
WT_unit_investment_cost = 99840;

DESD_Investment_cost = 0;
DESD_unit_investment_cost = 24960;

%% Constraint switches
Power_Balance_con = 1;

DESD_Dynamics_and_Capacity_Limit_con = 1;

Power_Limit_con = 1;

Gen_Operating_Duration_con = 0;
Gen_shutdown_start_time = 20;

%% Agent registry
agent_group_config = {
    'PVAgent',   'PV',   PV,   'PVAgent_ready';
    'WTAgent',   'WT',   WT,   'PVAgent_ready';
    'LoadAgent', 'Load', Load, 'LoadAgent_ready';
    'GenAgent',  'Gen',  Gen,  'GenAgent_ready';
    'DESDAgent', 'DESD', DESD, 'GenAgent_ready'
};

agent_registry = struct( ...
    'name', {}, ...
    'type', {}, ...
    'index', {}, ...
    'node', {}, ...
    'local_index', {}, ...
    'neighbor_indices', {}, ...
    'result_name', {}, ...
    'ready_group', {}, ...
    'enabled', {});

for group_idx = 1:size(agent_group_config, 1)
    prefix = agent_group_config{group_idx, 1};
    type_name = agent_group_config{group_idx, 2};
    node_ids = agent_group_config{group_idx, 3};
    ready_group = agent_group_config{group_idx, 4};

    for local_idx = 1:numel(node_ids)
        agent_name = sprintf('%s%d', prefix, local_idx);
        agent_registry(end + 1) = struct( ...
            'name', agent_name, ...
            'type', type_name, ...
            'index', node_ids(local_idx), ...
            'node', node_ids(local_idx), ...
            'local_index', local_idx, ...
            'neighbor_indices', [], ...
            'result_name', sprintf('Result_%s', agent_name), ...
            'ready_group', ready_group, ...
            'enabled', ActiveAgentMask(node_ids(local_idx)) ~= 0);
    end
end

[~, registry_order] = sort([agent_registry.index]);
agent_registry = agent_registry(registry_order);

for agent_idx = 1:numel(agent_registry)
    agent_registry(agent_idx).neighbor_indices = ...
        find(A(agent_registry(agent_idx).index, :) ~= 0);
end

agent_names = {agent_registry.name};
agent_name_map = containers.Map(agent_names, num2cell([agent_registry.index]));
global_comm_state_name = 'GlobalAgentCommState';

%% Shared communication bus
elem_Lambda = Simulink.BusElement;
elem_Lambda.Name = 'Lambda_Vector';
elem_Lambda.DataType = 'double';
elem_Lambda.Dimensions = [1 24];

elem_DeltaP = Simulink.BusElement;
elem_DeltaP.Name = 'DeltaP_Vector';
elem_DeltaP.DataType = 'double';
elem_DeltaP.Dimensions = [1 24];

AgentMessageBus = Simulink.Bus;
AgentMessageBus.Elements = [elem_Lambda, elem_DeltaP];

init_struct.Lambda_Vector = zeros(1, T);
init_struct.DeltaP_Vector = zeros(1, T);

GlobalAgentCommState = Simulink.Signal;
GlobalAgentCommState.DataType = 'Bus: AgentMessageBus';
GlobalAgentCommState.Complexity = 'real';
GlobalAgentCommState.Dimensions = [N 1];
GlobalAgentCommState.InitialValue = 'repmat(init_struct, N, 1)';
GlobalAgentCommState.StorageClass = 'ExportedGlobal';

%% Ready signals and result stores
ready_signal_names = {'PVAgent_ready', 'LoadAgent_ready', 'GenAgent_ready'};
for ready_idx = 1:numel(ready_signal_names)
    ready_signal = Simulink.Signal;
    ready_signal.DataType = 'double';
    ready_signal.StorageClass = 'ExportedGlobal';
    ready_signal.Dimensions = [1, 1];
    ready_signal.Complexity = 'real';
    ready_signal.InitialValue = '0';
    assignin('base', ready_signal_names{ready_idx}, ready_signal);
end

dispatch_dim = [1 24];

% Result signals keep the legacy Result_<AgentName> names.
for agent_idx = 1:numel(agent_registry)
    result_signal = Simulink.Signal;
    result_signal.Dimensions = dispatch_dim;
    result_signal.DataType = 'double';
    result_signal.Complexity = 'real';
    result_signal.InitialValue = '0';
    result_signal.CoderInfo.StorageClass = 'Auto';
    assignin('base', agent_registry(agent_idx).result_name, result_signal);
end

function parameter = makeUncertaintyParameter(value)
    parameter = Simulink.Parameter(value);
    parameter.DataType = 'double';
    parameter.CoderInfo.StorageClass = 'Auto';
end

function error_curve = generateSmoothError(stream, n_agent, T)
    raw_error = 2 * rand(stream, n_agent, T) - 1;
    error_curve = movmean(raw_error, 3, 2);

    for i = 1:n_agent
        max_abs = max(abs(error_curve(i, :)));
        if max_abs > 0
            error_curve(i, :) = error_curve(i, :) / max_abs;
        end
    end
end

function validateMicrogridConfiguration(active_mask, adjacency, agent_names)
    N = numel(active_mask);
    tolerance = 1e-12;

    if ~isequal(size(active_mask), [1, N]) || ~all(active_mask == 0 | active_mask == 1)
        error('Microgrid:InvalidActiveMask', ...
            'The component access mask must contain exactly %d logical values.', N);
    end
    if ~any(active_mask)
        error('Microgrid:NoActiveAgents', ...
            'At least one microgrid component must be connected.');
    end
    if ~isnumeric(adjacency) || ~isreal(adjacency) || ~isequal(size(adjacency), [N, N])
        error('Microgrid:InvalidAdjacencySize', ...
            'AdjacencyConfig must be a real %d-by-%d numeric matrix.', N, N);
    end
    if any(~isfinite(adjacency), 'all') || any(adjacency < 0, 'all')
        error('Microgrid:InvalidAdjacencyWeights', ...
            'AdjacencyConfig must contain finite nonnegative weights.');
    end
    if any(abs(diag(adjacency)) > tolerance)
        error('Microgrid:InvalidAdjacencyDiagonal', ...
            'AdjacencyConfig must have a zero diagonal.');
    end
    if max(abs(adjacency - adjacency.'), [], 'all') > tolerance
        error('Microgrid:AsymmetricAdjacency', ...
            'AdjacencyConfig must be symmetric because consensus requires an undirected graph.');
    end

    active = find(active_mask ~= 0);
    if numel(active) <= 1
        return;
    end

    active_adjacency = adjacency(active, active) > tolerance;
    visited = false(1, numel(active));
    pending = 1;
    visited(1) = true;
    while ~isempty(pending)
        current = pending(1);
        pending(1) = [];
        neighbors = find(active_adjacency(current, :) & ~visited);
        visited(neighbors) = true;
        pending = [pending, neighbors]; %#ok<AGROW>
    end

    if ~all(visited)
        missing_names = strjoin(agent_names(active(~visited)), ', ');
        error('Microgrid:DisconnectedActiveTopology', ...
            ['The active communication graph is disconnected. ' ...
             'Unreachable active components: %s.'], missing_names);
    end
end
