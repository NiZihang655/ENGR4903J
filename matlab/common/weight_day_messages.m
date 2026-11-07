function y = weight_day_messages(u,W,agentIndex)
%#codegen
% Shared production kernel: each horizon column has its own graph weights.
y=u;
for neighbor=1:13
    for hour=1:24
        y(neighbor).Lambda_Vector(hour)=u(neighbor).Lambda_Vector(hour)*W(agentIndex,neighbor,hour);
        y(neighbor).DeltaP_Vector(hour)=u(neighbor).DeltaP_Vector(hour)*W(agentIndex,neighbor,hour);
    end
end
end
