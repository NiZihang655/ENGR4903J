function add_stage03_regulator(mdl,root,island,edges,commOnline)
% Place the regulator behind Gen1 isolation and its existing current sensor.
copyfile(fullfile(root,'matlab','+stage03island'),fullfile(pwd,'+stage03island'));
ssc_build('stage03island');
parent=[mdl '/GenAgent1/Infrastructure'];
b=[parent '/IslandRegulator']; load_system('stage03island_lib');
blocks=find_system('stage03island_lib','SearchDepth',1,'BlockType','SimscapeBlock');
assert(isscalar(blocks)); add_block(blocks{1},b);
add_block([mdl '/DayClock'],[parent '/IslandClock']);
add_block([mdl '/TieCommand'],[parent '/IslandMode'],'Table',mat2str(double(island)),'BreakpointsForDimension1',edges);
add_line(parent,'IslandClock/1','IslandMode/1');
cv=[parent '/IslandEnable']; add_block([mdl '/LoadAgent2/Access_Control_PS_Conn1'],cv);
add_line(parent,'IslandMode/1','IslandEnable/1');
r=get_param(b,'PortHandles'); c=get_param(cv,'PortHandles');
% Right-side ports are electrical n, enable, and voltage boost, in that order.
sensor=get_param([parent '/meas cur2'],'PortHandles');
neg=get_param([parent '/Conn2'],'PortHandles');
add_line(parent,sensor.LConn(1),r.LConn(1),'autorouting','on');
add_line(parent,neg.RConn(1),r.RConn(1),'autorouting','on');
add_line(parent,c.RConn(1),r.RConn(2),'autorouting','on');
if nargin<5
    add_block('simulink/Sources/Constant',[parent '/ReferenceBoost'],'Value','0');
else
    % Track 480 V at the remote terminal, leaving 5 V above the study's
    % 475 V check. Bound the reference increase to 22 V and each active
    % update to 5 V/min. The delayed sample breaks the electrical loop.
    add_block([mdl '/DayVoltage_CommCenter'],[parent '/RemoteVoltage']);
    add_block('simulink/Discrete/Unit Delay',[parent '/LastRemoteVoltage'], ...
        'SampleTime','60','InitialCondition','500');
    add_line(parent,'RemoteVoltage/1','LastRemoteVoltage/1');
    add_block([parent '/IslandMode'],[parent '/RemoteOnline'], ...
        'Table',mat2str(double(island & commOnline)));
    add_line(parent,'IslandClock/1','RemoteOnline/1');
    control=[parent '/ReferenceBoost'];
    add_block('simulink/User-Defined Functions/MATLAB Function',control);
    sf=sfroot; chart=sf.find('-isa','Stateflow.EMChart','Path',control);
    chart.ChartUpdate='DISCRETE'; chart.SampleTime='60';
    chart.Script=sprintf(['function boost=f(lastVoltage,online)\n' ...
        'persistent offset\nif isempty(offset), offset=0; end\n' ...
        'if online>0.5\n' ...
        '    step=min(5,max(-5,0.45*(480-lastVoltage)));\n' ...
        '    offset=min(22,max(0,offset+step));\n' ...
        'else\n    offset=0;\nend\nboost=offset;\nend']);
    add_line(parent,'LastRemoteVoltage/1','ReferenceBoost/1');
    add_line(parent,'RemoteOnline/1','ReferenceBoost/2');
    add_block([mdl '/GridCurrent_Log'],[parent '/ReferenceBoostLog'], ...
        'VariableName','DayIslandBoostV','SampleTime','60','MaxDataPoints','inf');
    add_line(parent,'ReferenceBoost/1','ReferenceBoostLog/1');
end
converter=[parent '/BoostToPhysical'];
add_block(cv,converter,'Unit','V');
add_line(parent,'ReferenceBoost/1','BoostToPhysical/1');
p=get_param(converter,'PortHandles');
add_line(parent,p.RConn(1),r.RConn(3),'autorouting','on');
end

