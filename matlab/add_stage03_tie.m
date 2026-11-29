function add_stage03_tie(mdl,tie,edges)
agent=[mdl '/LoadAgent2'];
sw=[mdl '/GridTie']; cv=[mdl '/TieConverter'];
src=get_param([mdl '/DC Voltage Source'],'PortHandles');
sensor=get_param([mdl '/Current Sensor'],'PortHandles');
add_block([agent '/Bus_Isolation_Switch_Conn1'],sw);
add_block([agent '/Access_Control_PS_Conn1'],cv);
s=get_param(sw,'PortHandles'); c=get_param(cv,'PortHandles');
delete_line(get_param(src.LConn(1),'Line'));
add_line(mdl,src.LConn(1),s.LConn(1));
add_line(mdl,s.RConn(2),sensor.LConn(1));
add_line(mdl,c.RConn(1),s.RConn(1));
add_block([agent '/DayClosed_Hospital'],[mdl '/TieCommand'],'Table',mat2str(double(tie)),'BreakpointsForDimension1',edges);
add_line(mdl,'DayClock/1','TieCommand/1'); add_line(mdl,'TieCommand/1','TieConverter/1');
converter=find_system(mdl,'SearchDepth',1,'MaskType','PS-Simulink Converter');
assert(isscalar(converter));
add_block([mdl '/DayTime_Log'],[mdl '/GridCurrent_Log'],'VariableName','GridCurrent');
p=get_param(converter{1},'PortHandles'); q=get_param([mdl '/GridCurrent_Log'],'PortHandles');
add_line(mdl,p.Outport(1),q.Inport(1));
end
