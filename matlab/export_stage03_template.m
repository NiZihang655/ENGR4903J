function export_stage03_template(out,job)
r=struct('error',out.ErrorMessage,'job',job,'dispatch','Frozen hourly loads and renewable forecasts; explicit storage W plus optimized reserve. Gen1 regulates the island with current limit and DC-link capacitance.');
if ismember('DayTime',out.who)
    clock=out.DayTime; r.end_seconds=clock.Data(end);
    offset=clock.Time(end)-clock.Data(end); T=table;
    names=out.who;
    for id=names(:)'
        key=id{1};
        if startsWith(key,{'DayPowerW_','DaySOCPercent_','DayVoltageV_','DayCurrentA_','DaySwitch_','DayAllowedPower_'}) || strcmp(key,'GridCurrent')
            s=out.get(key); keep=s.Time>=offset-1e-5;
            if isempty(T), T.seconds=s.Time(keep)-offset; end
            assert(max(abs(T.seconds-(s.Time(keep)-offset)))<1e-4);
            T.(key)=s.Data(keep);
        end
    end
    writetable(T,'measured.csv');
end
fid=fopen('run.json','w','n','UTF-8');fprintf(fid,'%s',jsonencode(r,'PrettyPrint',true));fclose(fid);
end


