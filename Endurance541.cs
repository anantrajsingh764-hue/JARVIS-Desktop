using System;
using System.Diagnostics;
using System.Windows;
using System.Windows.Threading;
using System.IO;
partial class JarvisOrb {
 void Endurance541(Application app,Stopwatch clock,int seconds){
  if(!checking||!File.Exists(System.IO.Path.Combine(root,"orb-check.flag")))throw new InvalidOperationException();
  soak61=true;preview54=true;auroraEnabled=true;InitAuroraWindows();
  opts["Reduced motion"]=1;opts["Particles"]=3000;mic=false;Enter54();frames54.Stop();
  bool recallTest=File.Exists(System.IO.Path.Combine(root,"memory611.flag"));
  int frames=0,commands=0;double next=0;int stage=0;
  var tick=new DispatcherTimer(DispatcherPriority.Background){Interval=TimeSpan.FromSeconds(3)};
  Action<string> log=kind=>{
   using(var p=Process.GetCurrentProcess()){
    p.Refresh();
    File.AppendAllText("endurance.log",String.Format("{0:O} {1} elapsed={2:F1}s renders={3} commands={4} replies={5} handles={6} MiB={7:F1} cpu_s={8:F2} threads={9} receipts={10}\n",DateTime.UtcNow,kind,clock.Elapsed.TotalSeconds,frames,commands,soakReplies,p.HandleCount,p.WorkingSet64/1048576.0,p.TotalProcessorTime.TotalSeconds,p.Threads.Count,acks61));
   }
  };
  tick.Tick+=(s,e)=>{
   try{
    double t=clock.Elapsed.TotalSeconds;
    if(t>45&&(!ready||failed))throw new Exception("Offline");
    if(!ready)return;
    if(recallTest){
     if(commands==0){soakReplies=0;Post("chat","What's my favorite subject for JEE preparation?");commands++;return;}
     if(soakReplies>0){
      if(message.IndexOf("Physics",StringComparison.OrdinalIgnoreCase)<0)throw new Exception("Incorrect memory");
      log("PASS");tick.Stop();app.Shutdown(0);return;
     }
     if(t>45)throw new Exception("Timeout");
     return;
    }
    if(commands==0)soakReplies=0;
    if(t>=next){
     if(soakReplies<commands)throw new Exception("Missing reply");
     if(t>=seconds){if(acks61!=commands||!cortexData60.ContainsKey("usage61")||Num61(SubDict60(cortexData60,"usage61"),"attempts")!=0)throw new Exception("UI receipt missing");log("PASS");tick.Stop();app.Shutdown(0);return;}
     log("sample");Post("chat",new[]{"cortex open cortex Center","Show Diagnostics","Show API usage","Show my memories"}[commands%4]);commands++;next=t+30;
     Layout54(new[]{"Command","Conversation","Ambient","Focus"}[stage++%4]);
    }
    Refresh54();Paint54(.1,frames%2==0?"idle":"listening",1,true);Snapshot54(480);frames++;
   }catch(Exception ex){log("FAILED "+ex.GetType().Name);tick.Stop();app.Shutdown(6);}
  };
  app.Exit+=(s,e)=>{closing=exiting=true;StopEngine();ShutdownAurora();};
  Start();tick.Start();app.Run();
 }
 bool soak61;
 int soakReplies,acks61;
}

