function add_stage03_regulator(mdl,root,island,edges)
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
% Ports on the right are in declaration order: electrical n then PS input.
sensor=get_param([parent '/meas cur2'],'PortHandles');
neg=get_param([parent '/Conn2'],'PortHandles');
add_line(parent,sensor.LConn(1),r.LConn(1),'autorouting','on');
add_line(parent,neg.RConn(1),r.RConn(1),'autorouting','on');
add_line(parent,c.RConn(1),r.RConn(2),'autorouting','on');
end

