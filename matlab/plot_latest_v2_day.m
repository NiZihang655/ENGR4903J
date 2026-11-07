function plot_latest_v2_day(outputDir)
% Plot exported actual Simulink signals; this function never synthesizes data.
f=figure('Visible','off','Position',[50 50 1100 1000],'Color','white');
if isprop(f,'Theme'), set(f,'Theme','light'); end
cleanup=onCleanup(@() close(f));
tiledlayout(4,1,'TileSpacing','compact');
nexttile; power=readmatrix(fullfile(outputDir,'DayTargetPower_PV1.csv'));
measured=readmatrix(fullfile(outputDir,'DayPowerW_PV1.csv'));
plot(power(:,2)/3600,power(:,3)/1000,'LineWidth',1.3); hold on;
plot(measured(:,2)/3600,abs(measured(:,3))/1000,'LineWidth',1);
xline(8,'--'); xline(12,'--'); xlim([0 24]); grid on;
ylabel('PV1 power (kW)'); legend('Power command','Measured magnitude','Location','best');
nexttile; power=readmatrix(fullfile(outputDir,'DayTargetPower_ResArea1.csv'));
measured=readmatrix(fullfile(outputDir,'DayPowerW_ResArea1.csv'));
plot(power(:,2)/3600,power(:,3)/1000,'LineWidth',1.3); hold on;
plot(measured(:,2)/3600,abs(measured(:,3))/1000,'LineWidth',1);
xline(10,'--'); xlim([0 24]); grid on; ylabel('ResArea1 / Load1 power (kW)');
nexttile; current=readmatrix(fullfile(outputDir,'DayCurrentA_PV2.csv'));
closed=readmatrix(fullfile(outputDir,'DaySwitch_PV2.csv'));
yyaxis left; plot(current(:,2)/3600,abs(current(:,3)),'LineWidth',1.3); ylabel('|PV2 current| (A)');
yyaxis right; stairs(closed(:,2)/3600,closed(:,3),'LineWidth',1); ylim([-0.1 1.1]); ylabel('Switch closed');
xline(14,'--'); xline(16,'--'); xlim([0 24]); grid on; xlabel('Effective day time (hours after dispatch readiness)');
nexttile; probe=readmatrix(fullfile(outputDir,'DayCommProbe.csv'));
weights=probe(end,3:26); contribution=max(abs(probe(:,51:74)),[],1);
yyaxis left; stairs(0:24,[weights weights(end)],'LineWidth',1.3); ylabel('W(1,2,h)');
yyaxis right; stairs(0:24,[contribution contribution(end)],'LineWidth',1); ylabel('Max |weighted message|');
xlim([0 24]); grid on; xlabel('Scheduling horizon hour (all 24 columns computed before physical day)');
exportgraphics(f,fullfile(outputDir,'actual_day_signals.png'),'Resolution',150);
end
