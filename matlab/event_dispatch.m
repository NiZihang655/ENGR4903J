function plan = event_dispatch(hour,soc,folder)
% Invoked at an event by the running plant. Columns are absolute day hours.
% The forecast planner supplies a feasible energy boundary at the next event.
% Only online agents exchange messages and dispatch the intervening hours.
folder=char(folder);
settings=load(fullfile(folder,'event_config.mat'),'cfg');
cfg=settings.cfg;
first=hour+1;
next=find(cfg.events(first+1:end),1);
if isempty(next), next=25-first; end
slots=first:first+next-1;
online=cfg.enabled(:,first);
initial=soc(:).*cfg.capacity/100;
target=cfg.target;
bat=[6 7 10 12];
if slots(end)<24 && any(online(bat))
    target=boundary_energy(cfg,first,numel(slots),initial);
end
[p,iterations,residual,weights]=segment_consensus(cfg,slots,online,initial,target);
plan=zeros(6,24);
plan(:,slots)=p([3 8 bat],:);
% Hold the last scheduled value beyond the segment for the native table's
% interpolation. The next event replaces that part before execution.
plan(:,slots(end)+1:end)=repmat(plan(:,slots(end)),1,24-slots(end));
record=struct('hour',hour,'until_hour',slots(end),'online',online,'weights',weights, ...
    'soc_percent',soc,'boundary_target_Wh',target,'iterations',iterations, ...
    'balance_residual_W',residual,'dispatch_W',p,'grid_tie',cfg.tie(first));
path=fullfile(folder,sprintf('event_%02d.json',hour));
fid=fopen(path,'w'); assert(fid>=0,'Cannot write %s',path);
cleanup=onCleanup(@() fclose(fid)); fprintf(fid,'%s',jsonencode(record));
end

function target=boundary_energy(c,first,nSegment,initial)
% Full remaining horizon, in kW/kWh. Future connections are forecast data.
% No communication with a future participant is required.
gen=[3 8]; bat=[6 7 10 12]; hours=first:24; n=numel(hours);
on=c.enabled([gen bat],hours);
lo=[c.genMin;c.batMin].*on/1000; hi=[c.genMax;c.batMax].*on/1000;
integration=kron(sparse(tril(ones(n))),[sparse(4,2) speye(4)]);
energy=initial/1000;
A=[integration;-integration];
b=[repmat(energy-c.floor/1000,n,1);repmat(c.ceiling/1000-energy,n,1)];
terminal=integration(end-3:end,:); used=any(on(3:6,:),2);
balance=kron(speye(n),ones(1,6));
Aeq=[balance;terminal(used,:)];
beq=[sum(c.fixed(:,hours),1).'/1000;energy(used)-c.target(used)/1000];
H=kron(speye(n),diag([2*c.a*1000;zeros(4,1)]));
linear=repmat([c.b;zeros(4,1)],n,1);
options=optimoptions('quadprog','Display','off','ConstraintTolerance',1e-9);
[x,~,flag]=quadprog(H,linear,A,b,Aeq,beq,lo(:),hi(:),[],options);
assert(flag>0,'Event:Infeasible','No feasible remaining-day plan at %02d:00 (quadprog %d).',first-1,flag);
power=reshape(x,6,n);
target=initial-1000*sum(power(3:6,1:nSegment),2);
end

function [p,iteration,residual,W]=segment_consensus(c,s,online,initial,target)
% Same projected power, mismatch, price and storage dual updates as the
% native CoDEMS charts, restricted to the currently connected subgraph.
gen=[3 8]; bat=[6 7 10 12]; n=numel(s);
W=zeros(13); members=find(online); count=numel(members);
p=zeros(13,n);
assert(~any(c.fixed(~online,s),'all'),'Offline profile has nonzero power.');
if count==0, iteration=0; residual=0; return; end
W(online,online)=1/count;
w=W(members,members);
mismatch=c.fixed(members,s); price=zeros(count,n); local=zeros(count,n);
[g,gr]=ismember(gen,members); gr=gr(g);
[b,br]=ismember(bat,members); br=br(b);
upper=zeros(nnz(b),n); lower=upper; terminal=zeros(nnz(b),1);
for iteration=1:c.maxIterations
    old=local;
    fuel=2*c.a(g).*local(gr,:)+c.b(g);
    local(gr,:)=min(c.genMax(g),max(c.genMin(g),local(gr,:)+c.genStep*(price(gr,:)+c.rho*mismatch(gr,:)-fuel)));
    dual=flip(cumsum(flip(upper-lower,2),2),2);
    local(br,:)=min(c.batMax(b),max(c.batMin(b),local(br,:)+c.batStep*(price(br,:)+c.rho*mismatch(br,:)+dual+terminal)));
    e=initial(b)-cumsum(local(br,:),2);
    v1=e-c.ceiling(b); v2=c.floor(b)-e; vT=e(:,end)-target(b);
    upper=max(0,upper+c.upperStep*v1); lower=max(0,lower+c.lowerStep*v2);
    terminal=terminal+c.terminalStep*vT;
    dm=w*mismatch+old-local; pr=w*price+c.priceStep*mismatch;
    if iteration>1000
        common=vecnorm(pr-price,2,2)<0.1 & vecnorm(dm,2,2)<0.1;
        genOK=vecnorm(local(gr,:)-old(gr,:),2,2)./(vecnorm(old(gr,:),2,2)+0.1)<0.1;
        batOK=vecnorm(local(br,:)-old(br,:),2,2)<0.1 & ...
            vecnorm(max(v1,0),2,2)+vecnorm(max(v2,0),2,2)<0.1 & abs(vT)<0.1;
        if all(common) && all(genOK) && all(batOK), break; end
    end
    price=pr; mismatch=dm;
end
assert(iteration<c.maxIterations,'Event:NotConverged','Online dispatch did not converge at %02d:00.',s(1)-1);
p(members,:)=local;
residual=max(abs(sum(c.fixed(:,s),1)-sum(p,1)));
assert(residual<=count*0.1+1e-7,'Event:Balance','Consensus lost its power-balance invariant.');
end
