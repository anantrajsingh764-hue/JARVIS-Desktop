using System;
using System.IO;
using System.Windows;
using System.Diagnostics;
using System.Windows.Threading;
using System.Windows.Media;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 int benchFrames54;
 void Bench54(Application app,Stopwatch clock){
  preview54=true;auroraEnabled=true;auroraMode="compact";mic=true;voice="ready";ready=false;
  frames54.Tick+=(s,e)=>Tick54();
  Enter54();ready=true;
  var proc=Process.GetCurrentProcess();
  string report="Tier "+(RenderCapability.Tier>>16)+" capture exclusion "+excluded54+"\n";
  int stage=0;
  var timer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(2)};
  var cpu=proc.TotalProcessorTime;
  timer.Tick+=(s,e)=>{
   try{
    if(stage>0){
     double secs=clock.Elapsed.TotalSeconds;proc.Refresh();
     report+=String.Format("{0} updates/s {1:F1}, ms/update {2:F2}, CPU {3:F2}%, working set {4:F1} MiB, handles {5}\n",state,benchFrames54/secs,1000*secs/benchFrames54,(proc.TotalProcessorTime-cpu).TotalSeconds/secs/Environment.ProcessorCount*100,proc.WorkingSet64/1048576.0,proc.HandleCount);
     AssertUI(benchFrames54>0&&frames54.IsEnabled,"Rendering");
    }
    if(stage==1)state="listening";
    if(stage==2){
     timer.Stop();ready=false;state="idle";opts["Reduced motion"]=1;
     for(int i=0;i<5;i++){
      Receive(new Dict{{"type","nav_hide"}});AssertUI(!centre.IsVisible&&!frames54.IsEnabled,"hide");
      Receive(new Dict{{"type","nav_show"}});AssertUI(centre.IsVisible&&frames54.IsEnabled,"restore");
      Leave54("");AssertUI(!full54&&auroraCompactWin.IsVisible,"compact");
      Enter54();
     }
     foreach(string t in new[]{"expanded","compact","stark","world","activity","memory","goals","privacy","api","diagnostics","settings","palette","stark"}){
      var sw=Stopwatch.StartNew();Show61(t);centre.UpdateLayout();
      AssertUI(Visible61(t),"transition "+t);report+=t+" layout "+sw.ElapsedMilliseconds+" ms\n";
     }
     report+="5 navigation and compact cycles passed\n";
     opts["Glow"]=.75;layout54="302";journal.minutes=42;
     var copy=js.Deserialize<Preferences54>(js.Serialize(new Preferences54{options=opts,layout=layout54,study=journal}));
     AssertUI(copy.options["Glow"]==.75&&copy.layout=="302"&&copy.study.minutes==42,"settings");
     File.WriteAllText(System.IO.Path.Combine(dir,"window.txt"),report);
     closing=exiting=true;frames54.Stop();ShutdownAurora();app.Shutdown();return;
    }
    stage++;timer.Interval=TimeSpan.FromSeconds(5);clock.Restart();benchFrames54=0;cpu=proc.TotalProcessorTime;
   }catch(Exception ex){File.WriteAllText("bench-error.txt",ex.ToString());app.Shutdown(4);}
  };
  timer.Start();if(app.Run()!=0)throw new Exception("Window assertions failed. See benchmark report.");
 }
}

