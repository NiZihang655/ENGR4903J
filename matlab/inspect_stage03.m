function inspect_stage03(reference, output)
% Inventory physical terminals and their adjacent blocks without saving the model.
model = 'simulator_uncertainty';
assert(~bdIsLoaded(model));
load_system(fullfile(reference,[model '.slx']));
cleanup = onCleanup(@() close_system(model,0));
blocks = find_system(model,'SearchDepth',1,'Type','Block');
agents = blocks(~cellfun('isempty',regexp(blocks,'/(WT|Wind|Gen|DESD)Agent\d+$','once')));
for k=1:numel(agents)
    children=find_system(agents{k},'LookUnderMasks','all','Type','Block');
    blocks=[blocks; children(:)]; %#ok<AGROW>
end
rows=struct('path',{},'library',{},'parameters',{},'ports',{});
for block=unique(blocks(:))'
    b=block{1};
    pc=get_param(b,'PortConnectivity');
    if ~any(startsWith(string({pc.Type}),["LConn","RConn"],'IgnoreCase',true)), continue; end
    ports=cell(1,numel(pc));
    for n=1:numel(pc)
        ids=[pc(n).SrcBlock(:);pc(n).DstBlock(:)];
        ids=unique(ids(ids>0));
        ports{n}=struct('type',pc(n).Type,'neighbors',{arrayfun(@getfullname,ids,'UniformOutput',false)});
    end
    rows(end+1)=struct('path',b,'library',get_param(b,'ReferenceBlock'),'parameters',{get_param(b,'MaskValues')},'ports',{ports}); %#ok<AGROW>
end
fid=fopen(output,'w','n','UTF-8'); assert(fid>=0);
fc=onCleanup(@() fclose(fid));
fprintf(fid,'%s',jsonencode(rows,'PrettyPrint',true));
end

