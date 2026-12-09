function [plans,gates,tie,access,initialWh] = stage03_template_inputs(job,cfg)
% Engineering probe: scheduled resources follow explicit W requests. Enabled
% generators share positive residual demand in proportion to installed rating.
receipt=jsondecode(fileread(fullfile(job,'input_receipt.json')));
h=jsondecode(fileread(fullfile(job,'hours.json')));
initialWh=reshape(cfg.storage_initialization.E_init_Wh,1,4);
n=numel(h);
assert(n==24*numel(receipt.days));
plans=zeros(13,n); tie=false(1,n);
for day=1:numel(receipt.days)
    entry=receipt.days(day); f=fullfile(job,entry.file);
    md=java.security.MessageDigest.getInstance('SHA-256');
    bytes=java.nio.file.Files.readAllBytes(java.io.File(f).toPath());
    digest=lower(reshape(dec2hex(typecast(md.digest(bytes),'uint8'),2).',1,[]));
    assert(entry.day==day && strcmp(digest,entry.sha256));
    profile=load(f);
    for hour=1:24
        j=(day-1)*24+hour; s=h(j); tie(j)=s.grid_available && s.grid_tie_closed;
        for k=1:numel(cfg.components)
            p=cfg.components(k);
            if startsWith(p.id,'PV')
                factor=s.renewable_factors.(p.id); closed=factor>0;
            else
                closed=s.eligible.(p.id); factor=double(closed);
            end
            gates.(p.id).agent=p.agent;
            gates.(p.id).closed(j)=closed;
            gates.(p.id).gate(j)=closed;
            idx=strcmp(cfg.agent_order,p.agent);
            plans(idx,j)=profile.(p.forecast_field)(p.forecast_row,hour)*factor;
        end
        access.WTAgent1(j)=s.renewable_factors.WT1>0;
        plans(4,j)=profile.WT_profile(hour)*s.renewable_factors.WT1;
        for k=1:4
            id=sprintf('DESD%d',k); agent=sprintf('DESDAgent%d',k);
            connected=ismember(string(id),string(s.connected_storage));
            access.(agent)(j)=connected;
            if isfield(s.storage_power_w,id) && connected
                plans(strcmp(cfg.agent_order,agent),j)=s.storage_power_w.(id);
            end
            if isfield(s.arrivals,id)
                pct=s.arrivals.(id);
                assert(isequal(pct,50),'First connection of %s requires 50%% SOC.',id);
                initialWh(k)=cfg.storage_initialization.E_capacity_Wh(k)*pct/100;
            end
        end
        access.GenAgent1(j)=s.generators.Gen1; access.GenAgent2(j)=s.generators.Gen2;
        demand=sum(plans([2 5 9 13],j))-sum(plans([1 4 6 7 10 11 12],j));
        capacity=[4000*s.generators.Gen1;6000*s.generators.Gen2];
        plans([3 8],j)=capacity*max(0,min(1,demand/max(1,sum(capacity))));
    end
end
end
