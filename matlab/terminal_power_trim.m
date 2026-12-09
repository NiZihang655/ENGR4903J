function trim=terminal_power_trim(seconds,plan,soc,available,capacity,target,minimum,maximum)
% Correct measured tracking error in a battery's last connected hour.
% Equal and opposite generator corrections keep the scheduled net injection.
trim=zeros(6,1);
hour=min(24,floor((seconds+1e-4)/3600)+1);
remaining=hour-seconds/3600;
if remaining<=1e-6 || remaining>59/60+1e-6, return; end
last=available(3:6,hour) & ~any(available(3:6,hour+1:end),2);
if ~any(last), return; end
desired=(soc(:).*capacity/100-target)/remaining;
bat=plan(3:6,hour);
delta=(min(maximum(3:6),max(minimum(3:6),desired))-bat).*last;
need=-sum(delta);
gen=plan(1:2,hour);
if need>=0, margin=maximum(1:2)-gen; else, margin=gen-minimum(1:2); end
margin=max(0,margin).*available(1:2,hour);
room=sum(margin);
% Restrict only the direction for which balancing capacity is exhausted.
% Opposite battery corrections can still balance one another on an island.
if abs(need)>room
    limiting=(delta*need<0);
    excess=abs(need)-room;
    delta(limiting)=delta(limiting)*max(0,1-excess/sum(abs(delta(limiting))));
end
trim(3:6)=delta;
if room>0, trim(1:2)=-sum(delta)*margin/room; end
end
