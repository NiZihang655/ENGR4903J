function text=verify_saved_latest_v2_run(outputDir)
% Re-evaluate saved real outputs without executing or synthesizing a simulation.
saved=load(fullfile(outputDir,'simulation_output.mat'));
simOut=saved.simOut; applied=saved.applied; manifest=saved.manifest;
snapshot=jsondecode(fileread(fullfile(outputDir,'applied_configuration.json')));
cfg=read_day_configuration(fullfile(outputDir,'compiled.json'));
    clock=simOut.get('DayTime');
    seconds=double(clock.Data(:));
    assert(~isempty(seconds) && all(isfinite(seconds)),'LatestV2:Clock','Missing day-clock output.');
    assert(seconds(end)>=86400-1e-3,'LatestV2:IncompleteDay', ...
        'The effective day did not complete; final day time was %.6g seconds.',seconds(end));
    readyStart=double(clock.Time(end))-seconds(end);
    valid=seconds>0;
    clockTime=double(clock.Time(:));
    assert(any(valid) && max(abs(clockTime(valid)-seconds(valid)-readyStart))<1e-3, ...
        'LatestV2:Clock','The ready-gated clock paused or reset.');
    checks=struct('name',{},'passed',{},'detail',{});
    check(seconds(end)>=86400-1e-3 && seconds(end)<=86460,'effective_24_hours',seconds(end));
    check(strcmp(applied.scenario_sha256,cfg.scenario_sha256),'applied_scenario_identity',cfg.scenario_sha256);
    socStart=zeros(1,4);socEnd=zeros(1,4);
    for k=1:4
        signal=simOut.get(['DaySOCPercent_DESD' num2str(k)]);
        st=double(signal.Time(:))-readyStart;sv=double(signal.Data(:));
        first=find(abs(st)<1e-5,1,'last');assert(~isempty(first),'SOC:Start','Missing readiness-aligned initial SOC.');
        socStart(k)=sv(first);last=find(st<=86400+1e-5,1,'last');socEnd(k)=sv(last);
        err=abs(socStart(k)-cfg.storage_initialization.soc_percent(k));
        check(err<1e-6,['initial_soc_DESD' num2str(k)],struct('requested_percent',cfg.storage_initialization.soc_percent(k), ...
            'measured_percent',socStart(k),'absolute_error_percent',err,'tolerance_percent',1e-6));
    end
    write(fullfile(outputDir,'initial_soc_verification.json'),struct('scenario_sha256',cfg.scenario_sha256, ...
        'requested',cfg.storage_initialization,'actual_model_receipt',snapshot.storage_initialization, ...
        'ready_start_sim_seconds',readyStart,'measured_start_percent',socStart,'measured_end_percent',socEnd,'tolerance_percent',1e-6));
    names=simOut.who;
    terminalReport=struct();
    if any(strcmp(cfg.storage_initialization.contract,{'rated_soc_floor10_v3','rated_soc_terminal50_v2'}))
        status=simOut.get('DayScheduleStatus');
        check(double(status.Data(end))==1,'optimizer_converged',double(status.Data(end)));
        cap=reshape(cfg.storage_initialization.E_capacity_Wh,1,4);
        initial=reshape(cfg.storage_initialization.E_init_Wh,1,4);
        target=reshape(cfg.storage_initialization.E_target_Wh,1,4);
        terminalReport.planned_final_soc_percent=zeros(1,4);
        terminalReport.terminal_error_Wh=zeros(1,4);
        for k=1:4
            dispatch=simOut.get(['DayDispatch_DESD' num2str(k)]);
            plan=reshape(double(dispatch.Data),1,[]);
            assert(numel(plan)==24,'SOC:Dispatch','Expected 24 hourly dispatch values.');
            energy=initial(k)-cumsum(plan);
            residual=energy(end)-target(k);
            check(abs(residual)<0.1,['scheduled_terminal_soc_DESD' num2str(k)],residual);
            check(all(energy>=cfg.storage_initialization.E_min_Wh(k)-0.1 & energy<=cfg.storage_initialization.E_max_Wh(k)+0.1), ...
                ['scheduled_soc_bounds_DESD' num2str(k)],100*[min(energy),max(energy)]/cap(k));
            terminalReport.planned_final_soc_percent(k)=100*energy(end)/cap(k);
            terminalReport.terminal_error_Wh(k)=residual;
            if strcmp(cfg.storage_initialization.contract,'rated_soc_floor10_v3')
                soc=simOut.get(sprintf('DaySOCPercent_DESD%d',k));
                use=soc.Time>=readyStart-1e-5 & soc.Time<=readyStart+86400+1e-5;
                pct=reshape(double(soc.Data(use)),[],1);
                check(all(pct>=10-1e-6 & pct<=80+1e-6),sprintf('actual_soc_bounds_DESD%d',k),[min(pct),max(pct)]);
                power=simOut.get(sprintf('DayPowerW_DESD%d',k));
                watts=reshape(double(power.Data(use)),[],1);
                % Actual electrical power is held over each 60 s local solver step.
                measuredWh=cap(k)*pct/100;
                auditWh=measuredWh(1)-[0;cumsum(watts(1:end-1))/60];
                errWh=max(abs(measuredWh-auditWh));
                check(errWh<0.1,sprintf('actual_energy_balance_DESD%d',k),errWh);
                check(all(watts(pct<=10+1e-6)<=1),sprintf('no_discharge_at_floor_DESD%d',k),sum(pct<=10+1e-6));
            end
        end
        terminalReport.actual_final_soc_percent=socEnd;
        terminalReport.actual_minus_planned_pp=socEnd-terminalReport.planned_final_soc_percent;
        write(fullfile(outputDir,'terminal_soc_verification.json'),terminalReport);
    end
    for k=1:numel(names)
        name=names{k};
        if startsWith(name,'Day')
            signal=simOut.get(name);
            if isa(signal,'timeseries') && isnumeric(signal.Data)
                values=day_signal_values(signal);
                writematrix([double(signal.Time(:)),double(signal.Time(:))-readyStart,values],fullfile(outputDir,[name '.csv']));
            end
        end
    end
    % Hour-boundary samples may log before or after the discrete update.
    % Preserve the shared verifier rule: check gate/command states away
    % from the exact boundary (1 us tolerance).
    for k=1:numel(cfg.components)
        p=cfg.components(k);
        before=reshape(snapshot.forecast_before.(p.forecast_field)(p.forecast_row,:),1,24);
        actual=reshape(snapshot.forecast_applied.(p.forecast_field)(p.forecast_row,:),1,24);
        expected=before.*reshape(p.effective_scale,1,24);
        check(max(abs(actual-expected))<1e-8,['applied_forecast_' p.id],max(abs(actual-expected)));
        gate=simOut.get(['DayAvailability_' p.id]);
        t=double(gate.Time(:))-readyStart; values=double(gate.Data(:));
        use=t>1 & t<86400 & abs(t-round(t/3600)*3600)>1e-6; index=min(24,max(1,floor((t(use)+1e-5)/3600)+1));
        expected=double(p.enabled(:)).*double(p.closed(:));
        check(any(use) && max(abs(values(use)-expected(index)))<1e-12,['availability_' p.id],sum(use));
        branch=simOut.get(['DaySwitch_' p.id]);
        bt=double(branch.Time(:))-readyStart; bv=double(branch.Data(:));
        use=bt>1 & bt<86400 & abs(bt-round(bt/3600)*3600)>1e-6; index=min(24,max(1,floor((bt(use)+1e-5)/3600)+1));
        expected=double(p.closed(:));
        check(any(use) && max(abs(bv(use)-expected(index)))<1e-12,['switch_control_' p.id],sum(use));
        current=simOut.get(['DayCurrentA_' p.id]);
        ct=double(current.Time(:))-readyStart; cv=double(current.Data(:));
        steady=ct>120 & ct<86400 & mod(ct,3600)>120;
        index=min(24,max(1,floor((ct+1e-5)/3600)+1));
        isolated=steady & ~logical(p.closed(index));
        check(all(isfinite(cv)),['finite_actual_current_' p.id],numel(cv));
        if any(isolated)
            maxCurrent=max(abs(cv(isolated)));
            check(maxCurrent<0.02,['isolated_actual_current_' p.id],struct('max_abs_A',maxCurrent,'tolerance_A',0.02));
        end
        command=simOut.get(['DayTargetPower_' p.id]);
        pt=double(command.Time(:))-readyStart; pv=double(command.Data(:));
        index=min(24,max(1,floor((pt+1e-5)/3600)+1));
        off=pt>1 & pt<86400 & abs(pt-round(pt/3600)*3600)>1e-6 & (~logical(p.enabled(index)) | ~logical(p.closed(index)));
        if any(off), check(max(abs(pv(off)))<1e-8,['off_actual_power_command_' p.id],max(abs(pv(off)))); end
        measured=simOut.get(['DayPowerW_' p.id]);
        mt=double(measured.Time(:))-readyStart; mv=double(measured.Data(:));
        mi=min(24,max(1,floor((mt+1e-5)/3600)+1));
        offMeasured=mt>120 & mt<86400 & mod(mt,3600)>120 & ...
            (~logical(p.enabled(mi)) | ~logical(p.closed(mi)));
        check(all(isfinite(mv)),['finite_actual_power_' p.id],numel(mv));
        if any(offMeasured)
            error=max(abs(mv(offMeasured)));
            check(error<1,['off_measured_power_' p.id],struct('max_abs_W',error,'tolerance_W',1));
        end
        if startsWith(p.agent,'LoadAgent')
            steady=pt>120 & pt<86400 & mod(pt,3600)>120 & mod(pt,3600)<3480;
            expectedPower=reshape(actual,[],1);
            error=max(abs(pv(steady)-expectedPower(index(steady))));
            check(any(steady) && error<1e-6,['actual_load_power_command_' p.id],struct('max_abs_error_W',error));
        end
    end
    if isfield(manifest,'all_power_nodes')
        assert(numel(manifest.all_power_nodes)==13,'LatestV2:PowerCatalog','Expected thirteen power nodes.');
        for k=1:numel(manifest.all_power_nodes)
            id=manifest.all_power_nodes{k};
            power=simOut.get(['DayPowerW_' id]);
            t=double(power.Time(:))-readyStart; v=double(power.Data(:));
            use=t>=-1e-5 & t<=86400+1e-5;
            selectedTime=t(use); selectedPower=v(use);
            valid=numel(selectedTime)==1441 && all(isfinite(selectedPower));
            if valid, valid=max(abs(selectedTime-(0:60:86400)'))<1e-5; end
            check(valid,['all_node_power_' id],struct('samples',numel(selectedTime), ...
                'min_signed_W',min(selectedPower),'max_signed_W',max(selectedPower)));
        end
    end
    probe=simOut.get('DayCommProbe');
    for k=1:4
        for prefix={'DaySOCPercent_DESD','DayVoltageV_DESD'}
            name=[prefix{1} num2str(k)];
            signal=simOut.get(name);
            t=double(signal.Time(:))-readyStart; v=double(signal.Data(:));
            use=t>=-1e-5 & t<=86400+1e-5;
            selectedTime=t(use); selectedValue=v(use);
            valid=numel(selectedTime)==1441 && all(isfinite(selectedValue));
            if valid, valid=max(abs(selectedTime-(0:60:86400)'))<1e-5; end
            if startsWith(name,'DaySOC'), valid=valid && all(selectedValue>=-1e-8 & selectedValue<=100+1e-8); end
            check(valid,['timed_' name],struct('samples',numel(selectedTime)));
        end
    end
    values=day_signal_values(probe);
    check(size(values,1)>0 && size(values,2)==72,'actual_communication_probe_shape',size(values));
    weights=reshape(cfg.W(1,2,:),1,24);
    difference=abs(values(:,1:24)-weights);
    check(max(difference(:))<1e-12,'actual_comm_adapter_hourly_weights',weights);
    difference=abs(values(:,49:72)-values(:,1:24).*values(:,25:48));
    check(max(difference(:))<1e-10,'actual_neighbor_message_contribution',max(difference(:)));
    report=struct('status','completed','simulation_executed',true,'timed_events_executed',true, ...
        'matlab_release',version('-release'),'scenario_sha256',cfg.scenario_sha256, ...
        'effective_day_seconds',seconds(end),'ready_start_sim_seconds',readyStart, ...
        'model',manifest.model,'checks',checks,'output_dir',char(outputDir), ...
        'mapping_profile','report16_v1');
    report.storage_initialization=snapshot.storage_initialization;
    report.soc_start_percent=socStart;report.soc_end_percent=socEnd;
    report.terminal_soc=terminalReport;
    write(fullfile(outputDir,'run_result.json'),report);
    write(fullfile(outputDir,'run_progress.json'),struct('stage','completed'));
    text=jsonencode(report);
    function check(passed,name,detail)
        checks(end+1)=struct('name',name,'passed',logical(passed),'detail',detail);
        assert(passed,'LatestV2:Check','Failed: %s',name);
    end
end

function write(path,value)
fid=fopen(path,'w','n','UTF-8'); assert(fid>=0,'LatestV2:Output','Cannot write result.');
cleanup=onCleanup(@() fclose(fid)); fprintf(fid,'%s',jsonencode(value,'PrettyPrint',true));
end
