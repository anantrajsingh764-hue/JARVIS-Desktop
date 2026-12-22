using System;
using System.IO;
using System.Text;
using System.Globalization;
using System.Reflection;
using System.Threading;
using System.Collections.Generic;
using System.Diagnostics;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Markup;
using System.Windows.Threading;
using Path=System.IO.Path;
using Forms=System.Windows.Forms;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb:Window {
 static string home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
 static string dir=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"JarvisOrb");
 static string pref=Path.Combine(dir,"preferences.json");
 static string exe=Assembly.GetExecutingAssembly().Location;
 static string Read(string name){using(var r=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream(name)))return r.ReadToEnd();}
 static JavaScriptSerializer js=new JavaScriptSerializer();
 static string Val(Dict e,string k){return e.ContainsKey(k)?Convert.ToString(e[k],CultureInfo.InvariantCulture):"";}
 static bool True(Dict e,string k){return Val(e,k)=="True";}
 static SolidColorBrush ColorOf(string hex){var b=new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex));b.Freeze();return b;}
 Grid main,art;Viewbox view;TextBox input;Grid mini;Window bubble;
 Process engine; int id=0;
 bool ready=false,mic=true,speak=false,closing=false,wake=false,playing=false,shuffle=false,ring=false,failed=false,quiet=false;
 string state="idle",voice="starting",provider="",model="",hotkey="",message="",stt="",root="",pane="",track="",artist="",error="";
 readonly string session61=Guid.NewGuid().ToString("N");
 string test; bool checking{get{return !String.IsNullOrEmpty(test);}}
 List<string[]> history=new List<string[]>();
 Image[] layers=new Image[6]; RotateTransform[] rot=new RotateTransform[6]; ScaleTransform scale=new ScaleTransform();
 double level=0,pulse=0,angle=0;int noticeId=0;
 DispatcherTimer animation=new DispatcherTimer(),poll=new DispatcherTimer();
 T Get<T>(string name) where T:class {return main.FindName(name) as T;}
 TextBlock L(string name){return Get<TextBlock>(name);}
 Button B(string name){return Get<Button>(name);}
 void On(string name,Action cb){B(name).Click+=(s,e)=>cb();}
 void Later(int ms,Action cb){var t=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(ms)};t.Tick+=(s,e)=>{t.Stop();cb();};t.Start();}
 static void Fail(Exception ex){
   if(Environment.GetCommandLineArgs().Length==3 && Environment.GetCommandLineArgs()[1]=="--check")File.WriteAllText("failure.txt",ex.ToString());
   else MessageBox.Show("Jarvis Orb could not start. "+ex.GetBaseException().Message,"Jarvis Orb");
 }
 [STAThread] public static int Main(string[] args){
  if(args.Length==1&&args[0]=="--verify632")try{return Check632();}catch(Exception ex){Record632("check "+ex.GetType().Name);return 34;}
  if(args.Length>0&&args[0]=="--preview54")return PreviewMain54(args);
  if(args.Length==1&&args[0]=="--music-ocr")return MusicOcr.Run();
  bool check=args.Length==2&&args[0]=="--check", trayBoot=!check&&Array.IndexOf(args,"--tray")>=0;
  if(check&&Environment.GetEnvironmentVariable("ORB_CHECK_TRAY")=="1")trayBoot=true;
  if(!check){
   if(!Installed632(package632)){Record632("missing dependency");if(!trayBoot)MessageBox.Show("Missing FUSION components. Run the versioned launcher to check your installation.");return 20;}
   if(!Retire632()){Record632("older release still running");if(!trayBoot)MessageBox.Show("An older JARVIS session is still running. Exit it from the tray first.");return 21;}
  }
  bool fresh;
  using(var single=new Mutex(true,@"Local\JarvisOrb-2"+(check?"-check":""),out fresh)){
   if(!fresh){
     if(check)return 9;
     if(!trayBoot){
       try{
         using(var marker=EventWaitHandle.OpenExisting(@"Local\JarvisOrb-v50-open"))marker.Set();
       }catch{
         try{using(var prev=EventWaitHandle.OpenExisting(@"Local\JarvisOrb-show"))prev.Set();}catch{}
          MessageBox.Show("Quit the previous version of Jarvis from its tray menu, then open Jarvis 6.5.1 FUSION again.","JARVIS 6.5.1 FUSION");
       }
     }
     return 0;
   }
   try{
    var app=new Application{ShutdownMode=ShutdownMode.OnMainWindowClose};
    var w=new JarvisOrb(check?args[1]:"");
    app.MainWindow=w;
    app.SessionEnding+=(s,e)=>w.exiting=true;
    app.Exit+=(s,e)=>w.ShutDown();
    if(check) {w.ShowInTaskbar=false;w.ShowActivated=false;w.Opacity=0;w.WindowStartupLocation=WindowStartupLocation.Manual;w.Left=-20000;}
    else w.BindOpen();
    app.Startup+=(s,e)=>w.Launch(trayBoot);
    return app.Run();
   }catch(Exception e){Fail(e);return 2;}
  }
 }
 JarvisOrb(string check){
  test=check;
  Title="JARVIS 6.5.1 — FUSION";WindowStyle=WindowStyle.None;ResizeMode=ResizeMode.NoResize;AllowsTransparency=true;Background=Brushes.Transparent;
  WindowStartupLocation=WindowStartupLocation.CenterScreen;
  double factor=Math.Min(1,Math.Min((SystemParameters.WorkArea.Height-18)/682,(SystemParameters.WorkArea.Width-12)/840));
  Width=840*factor;Height=682*factor;
  main=(Grid)XamlReader.Parse(Read("view"));view=new Viewbox{Child=main};Content=view;
  input=Get<TextBox>("Input");
  Load(); L("Hint").MouseLeftButtonUp+=(s,e)=>{if(message!=""&&!failed)ShowPane("Conversation");};
  main.MouseLeftButtonDown+=(s,e)=>{if(e.GetPosition(main).Y<73 && e.ButtonState==MouseButtonState.Pressed)DragMove();};
  Get<Grid>("Orbit").MouseLeftButtonUp+=(s,e)=>Talk();
  input.TextChanged+=(s,e)=>L("Placeholder").Visibility=input.Text.Length==0?Visibility.Visible:Visibility.Hidden;
  input.KeyDown+=(s,e)=>{if(e.Key==Key.Enter){Send();e.Handled=true;}};
  PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape){if(pane!="")Dismiss();else Post("silence");}if(e.Key==Key.H && pane=="" && Keyboard.Modifiers==ModifierKeys.Control)ShowPane("Conversation");if(e.Key==Key.F11){SwitchDisplayMode("stark");e.Handled=true;}};
  On("Talk",Talk);On("Send",Send);On("Minimize",()=>WindowState=WindowState.Minimized);On("Close",()=>Close());On("Tray",Park);
  On("Galaxy",()=>ShowPane(MobileTitle));On("Alarms",()=>ShowPane(AlarmTitle));On("History",()=>ShowPane("Conversation"));On("Settings",()=>ShowPane("Settings"));On("Back",Dismiss);
  On("Music",()=>{ShowPane("Apple Music");Post("music");});On("Float",Float);
  On("Stop",()=>Post("silence"));
  On("Mic",ToggleMic);
  On("Speak",()=>{speak=!speak;Save();Update();Notify(speak?"Typed replies will be read aloud.":"Typed replies will appear as text only.");});
  Get<Grid>("Shade").MouseLeftButtonDown+=(s,e)=>{if(e.OriginalSource==Get<Grid>("Shade"))Dismiss();};
  art=Get<Grid>("Art");art.RenderTransform=scale;
  Decoration(deferAtmosphere:!checking||Array.IndexOf(Environment.GetCommandLineArgs(),"--preview54")>=0);
  animation.Interval=TimeSpan.FromMilliseconds(33);animation.Tick+=(s,e)=>Tick();
  poll.Interval=TimeSpan.FromSeconds(6);poll.Tick+=(s,e)=>{if(ready&&IsVisible&&WindowState!=WindowState.Minimized)Post("music");};
  StateChanged+=(s,e)=>RefreshTimers();
  Closing+=(s,e)=>{
    if(!exiting&&HasTray&&(!checking||closeToTray)){e.Cancel=true;Park();return;}
    ShutDown();
  };
 }
 void Launch(bool trayBoot){
  boot=!checking||trayBoot;
  if(!checking){
   ShowInTaskbar=false;ShowActivated=false;
   inTray=true;closeToTray=true;mode="never";manualPin=false;auroraEnabled=false;
  }
  if(!checking){Setup54();auroraEnabled=false;}
  CreateTray();
  if(!checking){ConfigureWatcher();}
  if(!checking){
   if(!HasTray){Record632("Tray icon unavailable");exiting=true;Application.Current.Shutdown(23);return;}
   UpdateTray();
  }else if(boot&&HasTray){inTray=true;UpdateOverlay();}
  else{Show();input.Focus();}
  Start();
  RefreshTimers();
  if(checking)StartOrbArt();
  if(checking)Later(28000,()=>{if(!passed){File.WriteAllText("timeout.txt",error+" "+state+" "+voice+" "+message);exiting=true;Application.Current.Shutdown(5);}});
 }
 bool artStarted=false;
 void StartOrbArt(){
  if(artStarted)return;
  artStarted=true;
  System.Threading.Tasks.Task.Run(()=>{
    for(int i=0;i<6;i++){
      int n=i;var src=Art.Draw(n);
      Dispatcher.BeginInvoke(new Action(()=>{layers[n].Source=src;if(n==5)drawn=true;}));
    }
  });
 }
 void Load(){
  if(!checking)try{
    var d=js.Deserialize<Dict>(File.ReadAllText(pref));root=Val(d,"root");mic=True(d,"mic");speak=True(d,"speak");quiet=True(d,"quiet");ReadBackground(d);ReadGalaxy(d);ReadStarkPrefs(d);ReadAuroraPrefs();
  }catch{ReadAuroraPrefs();}
  if(!checking&&Valid(profile632))root=profile632;
  if(!Valid(root)){
   string downloads=Path.Combine(home,"Downloads","jarvis-mark-ii-main");
   foreach(string f in new[]{Path.Combine(Path.GetDirectoryName(exe),"jarvis-mark-ii-main"),@"C:\Jarvis-5.2.1-Gemini\jarvis-mark-ii-main",@"C:\JARVIS\jarvis-mark-ii-main\jarvis-mark-ii-main",@"C:\JARVIS\jarvis-mark-ii-main",@"C:\JARVIS",Path.Combine(downloads,"jarvis-mark-ii-main"),downloads,Path.GetDirectoryName(exe),Path.Combine(home,"jarvis-mark-ii-main")})
     if(Valid(f)){root=f;break;}
  }
  if(checking)root=Path.GetFullPath(test);
 }
 bool Valid(string f){return !String.IsNullOrWhiteSpace(f)&& File.Exists(Path.Combine(f,".venv","Scripts","python.exe"))&&File.Exists(Path.Combine(f,"jarvis","app.py"))&&File.Exists(Path.Combine(f,"main.py"));}
 void Save(){if(checking)return;try{Directory.CreateDirectory(dir);File.WriteAllText(pref,js.Serialize(new{root,mic,speak,quiet,closeToTray,mode,orbSize,posX,posY,acceptedStartup,trayTipShown,watchLink,sayCalls,waAlerts,pauseForCall,lowPower,displayMode,starkTheme,animIntensity,hudScale,glowIntensity,hudOpacity,startupAnim,perfMode}));}catch{Notify("Could not save preferences.");}}
 void Choose(){
  using(var d=new Forms.FolderBrowserDialog{Description="Select your JARVIS Mark II folder containing main.py and .venv",ShowNewFolderButton=false}){
   if(d.ShowDialog()!=Forms.DialogResult.OK)return;
   if(!Valid(d.SelectedPath)){MessageBox.Show("Choose the folder containing main.py, jarvis and .venv.","JARVIS Orb");return;}
   root=d.SelectedPath;Save();Dismiss();Start();
  }
 }
 bool decoDone=false;
 void EnsureOrbDecorated(){if(decoDone)return;decoDone=true;Atmosphere();}
 void Decoration(bool deferAtmosphere=false){
  if(!deferAtmosphere){decoDone=true;Atmosphere();}
  Shortcuts();
  for(int i=0;i<6;i++){
   rot[i]=new RotateTransform();layers[i]=new Image{Width=352,Height=352,RenderTransformOrigin=new Point(.5,.5),RenderTransform=rot[i],Opacity=i==3?.94:1};
   art.Children.Add(layers[i]);
  }
  callRing=new Ellipse{Width=278,Height=278,Stroke=ColorOf("#75FFBB"),StrokeThickness=6,IsHitTestVisible=false,Visibility=Visibility.Collapsed};
  art.Children.Add(callRing);
 }
 Ellipse callRing;
 bool drawn,passed;
 void Tick(){
  if((!IsVisible||WindowState==WindowState.Minimized)&&(bubble==null||!bubble.IsVisible))return;
  pulse+=(level-pulse)*.26;level*=.87;
  double speed=state=="thinking"?4:state=="speaking"?2.3:state=="listening"?1.5:1;
  if(!quiet)angle+=.17*speed*animation.Interval.TotalMilliseconds/33.0;
  double u=angle*Math.PI/180;
  if(callFlash)callRing.Opacity=quiet?1:.7+.3*Math.Sin(u*18);
  rot[1].Angle=angle;rot[2].Angle=-angle*1.42+15;rot[3].Angle=-12+12*Math.Sin(u*2.6);rot[4].Angle=angle*.62;
  double z=quiet?1:1+.019*Math.Sin(u*7)+.14*pulse+(state=="listening"?.034:0);
  skyPulse.ScaleY=quiet?1:1+.04*Math.Sin(u*5)+.24*pulse;scale.ScaleX=z;scale.ScaleY=z;
  layers[1].Opacity=state=="listening"?1:.8;layers[2].Opacity=state=="listening"?.4:state=="thinking"?1:.82;
  layers[5].Opacity=quiet?1:.92+.07*Math.Cos(u*6);
  layers[3].Opacity=quiet?.94:.8+.19*Math.Cos(u*8);
  if(checking&&drawn&&message.StartsWith("It's ")&&!passed){passed=true;Later(230,Check);}
 }
 void Start(bool preserveTranscript=false){
  if(retiring)return;
  if(engine!=null){StopEngine();return;}
  missed=0;health541="Starting";
  focusPending=false;alarmRows.Clear();alarmTotal=0;
  ready=failed=ring=wake=false;state="idle";provider=model=stt=message=error=hotkey=track=artist="";L("Track").Text="Apple Music";voice=mic?"starting":"off";if(!preserveTranscript)history.Clear();sessionAwake=false;leavingByVoice=false;Update();
  if(!checking&&!Valid(root)){Error("Locate Mark II","Click the orb to choose your existing Jarvis folder.");return;}
  int current=++id;
  int newestLevel=0;
  try{
   var info=new ProcessStartInfo{
    FileName=checking?Environment.GetEnvironmentVariable("ORB_CHECK_PY"):Path.Combine(root,".venv","Scripts","python.exe"),
    WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
    Arguments="-B -u -X utf8 -c \"import base64,sys;exec(compile(base64.b64decode(sys.stdin.buffer.readline()),'<orb>','exec'))\""+(mic?"":" --muted")+(checking?" --orb-test":"")+(full54&&Option("Startup briefing")?" --stark-briefing":"")+((boot||inTray||preserveTranscript)?" --quiet-start":"")
   };
   info.EnvironmentVariables["CORTEX_SESSION61"]=session61;
   info.EnvironmentVariables["ORB_DESKTOP_EXE"]=exe;
   info.EnvironmentVariables["FUSION632_OWNER"]=Process.GetCurrentProcess().Id.ToString();
   info.EnvironmentVariables["PYTHONIOENCODING"]="utf-8";
   var p=new Process{StartInfo=info};engine=p;
   p.OutputDataReceived+=(s,e)=>{
     string line=e.Data;
     if(line!=null&&!line.StartsWith("@orb@"))return;
     int frame=line!=null&&line.StartsWith("@orb@{\"type\": \"level\"")?Interlocked.Increment(ref newestLevel):0;
     Dispatcher.BeginInvoke(new Action(()=>{
       if(closing||id!=current||(frame>0&&frame!=Volatile.Read(ref newestLevel)))return;
       if(line==null){
        if(leavingByVoice){Quit();return;}
        if(!failed){
          Recover541("Backend exited");
          Error("Jarvis stopped","Connection closed. See Diagnostics for recovery status.");
        }
        return;
       }
       try{Receive(js.Deserialize<Dict>(line.Substring(5)));}catch(Exception ex){if(checking)File.WriteAllText("receive-error.txt",ex.ToString());}
     }));
   };
   p.ErrorDataReceived+=(s,e)=>{
     if(e.Data==null)return;
     if(checking)try{File.AppendAllText("test-err.txt",e.Data+Environment.NewLine);}catch{}

   };
   p.Start();OpenPipe541(p,current);p.BeginOutputReadLine();p.BeginErrorReadLine();
   Write(Convert.ToBase64String(Encoding.UTF8.GetBytes(Read("bridge"))));
  }catch(Exception ex){Error("Couldn’t open Jarvis","Check the Mark II folder in Settings. "+ex.GetType().Name);}
 }
 void Post(string kind,string text="",string action=""){
   if(!ready)return;
   if(kind=="silence"){phase541="Cancelling";Log541(phase541);StarkSyncIntel();}
   try{Write(js.Serialize(new{kind,text,speak,action}));}catch{Error("Connection closed","Click the orb to restart Jarvis.");}
 }
 readonly List<string> playlistNames=new List<string>();
 [System.Runtime.InteropServices.DllImport("user32.dll")]
 static extern bool AllowSetForegroundWindow(int processId);
 void PassFocus(){
  if(!checking&&(IsActive||(full54&&centre.IsActive))&&engine!=null)try{AllowSetForegroundWindow(engine.Id);}catch{}
 }
 void AppleLibrary(){
   if(playlistNames.Count==0)return;
   PrefTitle("Playlists   ·   "+playlistNames.Count);
   foreach(string item in playlistNames){
     string label=item;
     var bar=new DockPanel{Margin=new Thickness(1,1,1,3)};
     foreach(string mode in new[]{"Shuffle","Play"}){
        string action=mode.ToLowerInvariant();
        var btn=Compact(mode,()=>{
         if(!ready)return;
         PassFocus();Dismiss();
         try{Write(js.Serialize(new{kind="playlist",action,name=label}));}catch{Notify("Restart Jarvis to reconnect.");}
        });
        DockPanel.SetDock(btn,Dock.Right);bar.Children.Add(btn);
     }
     var t=PrefText(label,14.5,"#E0EFFF",true);
     t.Margin=new Thickness(6,0,6,0);bar.Children.Add(t);Options.Children.Add(bar);
   }
 }
 void MusicRequest(string text){
  if(!ready)return;
  PassFocus();Dismiss();Post("chat",text);
 }
 void Send(){
  string t=input.Text.Trim();if(t.Length==0){input.Focus();return;}
  if(!ready){if(failed)Talk();return;}
  if(t.IndexOf("sk-omni_",StringComparison.OrdinalIgnoreCase)>=0){input.Clear();ShowPane("OmniGPT");return;}
  PassFocus();Post("chat",t);input.Clear();input.Focus();
 }
 void Talk(){
  if(failed){if(Valid(root)||checking)Start();else Choose();return;}
  if(!ready)return;
  if(state=="speaking"||ring){Post("silence");return;}
  if(!mic||voice=="off"){Notify("Turn on the microphone below to talk.");return;}
  if(voice!="ready"){Notify((voice=="starting"||voice=="loading")?("Speech recognition is warming up"+(String.IsNullOrEmpty(stt)?".":(": "+stt))):"Check your microphone and restart in Settings.");return;}
  if(state!="listening")Post("talk");
 }
 void Error(string title,string detail){focusPending=false;clockTick.Stop();failed=true;ready=false;error=title;message=detail;hudErrorMsg=title+(String.IsNullOrEmpty(detail)?"":": "+detail);sessionAwake=false;Update();StarkSyncAll();if(inTray)Balloon(title,"Open Jarvis from the tray to retry.");}
 string notice="";
 void Notify(string t){if(inTray){Balloon("JARVIS Orb",t);return;}int serial=++noticeId;notice=t;L("Hint").Text=t;Later(4500,()=>{if(serial==noticeId){notice="";Update();}});}
 void Receive(Dict d){
  string k=Val(d,"type");
  if(k=="approve632"){
   string key=Val(d,"token");
   int epoch=id;
   bool allow=!checking && full54 && centre!=null && centre.IsVisible && !hidden54 && centre.WindowState!=WindowState.Minimized && MessageBox.Show(centre,"Allow this one navigation action?\n\n"+Val(d,"text")+
    "\n\nOnly approve if this is your intended control. Approval expires in 30 seconds.","JARVIS FUSION 6.5.1",
    MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes;
   if(ready&&!closing&&id==epoch)try{Write(js.Serialize(new{kind="ui_result61",token=key,result=allow?"approve":"decline"}));}catch{}
   return;
  }
  if(!checking&&(k=="show"||k=="hide"||k=="toggle")){
   if(k!="show")TrayOnly632();
   else NotifyBridgeHudVis(full54&&!hidden54);
   return;
  }
  if(Cortex60Event(k,d)||Intelligence541Event(k,d)||Monitor541(k,d)||Dispatch54(k,d))return;
  switch(k){
    case "mobile":MobileResult(d);return;
    case "galaxy":RouteDevice(Val(d,"action"));return;
    case "schedule":ScheduleData(d);if(True(d,"saved"))focusPending=false;RefreshFocus();return;
    case "schedule_error":focusPending=false;RefreshFocus();scheduleError=Val(d,"text");ShowPane(AlarmTitle);return;
    case "level":level=Math.Min(1,Convert.ToDouble(d["value"]));if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);return;
    case "wake_pulse":if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);return;
    case "gateway":GatewayStatus(d);return;
    case "devices":{
      micDevices.Clear();voiceCatalog.Clear();providerRows.Clear();
      var ms=d.ContainsKey("mics")?d["mics"] as System.Collections.IEnumerable:null;if(ms!=null)foreach(var x in ms)if(x is string)micDevices.Add((string)x);
      var vs=d.ContainsKey("voices")?d["voices"] as System.Collections.IEnumerable:null;if(vs!=null)foreach(var x in vs)if(x is Dict)voiceCatalog.Add((Dict)x);
      var ps=d.ContainsKey("providers")?d["providers"] as System.Collections.IEnumerable:null;if(ps!=null)foreach(var x in ps)if(x is Dict)providerRows.Add((Dict)x);
      currentMicDev=Val(d,"mic");currentVoiceId=Val(d,"voice");
      if(starkPane=="Settings")OpenStarkModal("Settings");
      return;
    }
    case "telemetry":{
      double dv;int iv;
      if(double.TryParse(Val(d,"cpu"),NumberStyles.Float,CultureInfo.InvariantCulture,out dv))telCpu=dv;
      if(double.TryParse(Val(d,"ram"),NumberStyles.Float,CultureInfo.InvariantCulture,out dv))telRam=dv;
      if(double.TryParse(Val(d,"ram_used"),NumberStyles.Float,CultureInfo.InvariantCulture,out dv))telRamUsed=dv;
      if(double.TryParse(Val(d,"ram_total"),NumberStyles.Float,CultureInfo.InvariantCulture,out dv))telRamTot=dv;
      if(double.TryParse(Val(d,"gpu"),NumberStyles.Float,CultureInfo.InvariantCulture,out dv))telGpu=dv;
      if(double.TryParse(Val(d,"net_kbps"),NumberStyles.Float,CultureInfo.InvariantCulture,out dv))telNetKbps=dv;
      if(int.TryParse(Val(d,"bat_pct"),out iv))telBatPct=iv;
      if(d.ContainsKey("bat_plug"))telBatPlug=True(d,"bat_plug");
      if(int.TryParse(Val(d,"uptime_s"),out iv))telUptimeS=iv;
      string fg=Val(d,"fg_app");if(fg!="")activeFgApp=fg;
      if(int.TryParse(Val(d,"vol"),out iv)&&iv>=0)sysVol=iv;
      if(d.ContainsKey("muted"))sysMuted=True(d,"muted");
      if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);
      if(full54&&(d.ContainsKey("cpu")||d.ContainsKey("gpu")))Sample54(d.ContainsKey("gpu"));
      StarkSyncTelemetry();StarkSyncIntel();
      return;
    }
    case "net":netOnline=True(d,"online");StarkSyncTopAndCore();return;
    case "tool":{
      string nm=Val(d,"name"),app=Val(d,"app");
      activeTool=nm;if(app!="")activeFgApp=app;
      execProgress=0;
      actionTrace.Add(new[]{DateTime.Now.ToString("HH:mm:ss"),nm+(app==""?"":" -> "+app),"attempt"});
      if(actionTrace.Count>14)actionTrace.RemoveAt(0);
      if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);
      StarkSyncIntel();
      return;
    }
    case "ready":
     GatewayStatus(d);
     ready=true;NotifyBridgeHudVis(full54||!inTray);
     if(Val(d,"provider")!="")provider=Val(d,"provider");
     model=Val(d,"model");hotkey=Val(d,"hotkey").ToUpperInvariant();
     currentVoiceId=Val(d,"voice_id");
     var prs=d.ContainsKey("providers")?d["providers"] as System.Collections.IEnumerable:null;
     if(prs!=null){providerRows.Clear();foreach(var x in prs)if(x is Dict)providerRows.Add((Dict)x);}
     if(!True(d,"mic"))voice="off";
     if(checking&&!soak61){input.Text="time";Send();}else{
       SendSchedule("list");
       if(!inTray||(starkWin!=null&&starkWin.IsVisible)||auroraPanelShown||auroraCompactShown){Post("music");try{Write("{\"kind\":\"devices\"}");}catch{}}
      }if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);break;
    case "state":{
     string prev=state;state=Val(d,"state");
     if(state=="executing"){
       if(Val(d,"tool")!="")activeTool=Val(d,"tool");
       if(Val(d,"app")!="")activeFgApp=Val(d,"app");
     }else if(state=="interrupted"){
       TriggerInterruptedVisual();
     }else if(state=="idle"&&(prev=="executing"||prev=="thinking")){
       execProgress=phase541=="Completed"?100:0;
     }
     Activity();break;
    }
    case "voice":{
      voice=Val(d,"status");wake=True(d,"wake");stt=Val(d,"stt");sttPartial=Val(d,"partial");
      convSessionActive=True(d,"session");
      int sturn=0;int.TryParse(Val(d,"session_turns"),out sturn);convSessionTurns=sturn;
      StarkSyncTopAndCore();break;
    }
    case "dnd":dndEnabled=True(d,"enabled");StarkSyncTopAndCore();if(starkPane=="Command Hub")OpenStarkModal("Command Hub");return;
    case "api_usage":{lastApiUsage=d;if(starkPane=="Command Hub"&&hubTab=="api")BuildStarkHubPanel();return;}
    case "hub_data":{
      lastHubData=d;
      if(d.ContainsKey("dnd"))dndEnabled=True(d,"dnd");
      StarkSyncTopAndCore();
      if(starkPane=="Command Hub")BuildStarkHubPanel();
      return;
    }
    case "ai":
     provider=Val(d,"provider");
     if(Val(d,"model")!="")model=Val(d,"model");
     if(True(d,"online"))hudErrorMsg="";
     StarkSyncTopAndCore();
     break;
    case "ringing":ring=True(d,"on");if(pane==AlarmTitle)ShowPane(AlarmTitle);break;
    case "heard":case "reply":case "alert":
      notice="";
      message=Val(d,"text");history.Add(new[]{k=="heard"?"You":k=="reply"?"Jarvis":"Alert",message,DateTime.Now.ToString("HH:mm")});
      if(history.Count>100)history.RemoveAt(0);
      if(k=="heard"){activeTask=message.Length>72?message.Substring(0,69)+"...":message;execProgress=0;}
      if(k=="reply"){
        if(checking&&preview54){soakReplies++;if(message.Contains("is visible"))acks61++;}
        int lm;if(int.TryParse(Val(d,"latency_ms"),out lm)&&lm>0)lastLatencyMs=lm;
        if(!failed&&!message.StartsWith("I can't")&&!message.StartsWith("Error"))hudErrorMsg="";
        if(execProgress>0)execProgress=phase541=="Completed"?100:0;
      }
      if(k=="alert"&&(Val(d,"level")=="warning"||Val(d,"level")=="error"))hudErrorMsg=message;
      if(pane=="Conversation")ShowPane(pane);
      if(k=="alert"&&inTray)Balloon("Jarvis alert","Open Jarvis to see the full message.");
      if(checking&&boot&&k=="reply")Later(175,CheckTrayBoot);
      break;
    case "music_library":
      playlistNames.Clear();
      foreach(var entry in (System.Collections.IEnumerable)d["names"])if(entry is string)playlistNames.Add((string)entry);
      if(!inTray){Restore();ShowPane("Apple Music");Get<ScrollViewer>("Scroll").ScrollToVerticalOffset(230);}
      else Notify("Playlists ready in Apple Music controls.");
      return;
    case "music_panel":Restore();ShowPane("Apple Music");return;
    case "music":{
      string nt=Val(d,"title"),na=Val(d,"artist"),napp=Val(d,"app");
      bool np=True(d,"playing"),ns=True(d,"shuffle");
      int ps,ds,iv;
      if(int.TryParse(Val(d,"pos_s"),out ps))mediaPosS=ps;
      if(int.TryParse(Val(d,"dur_s"),out ds))mediaDurS=ds;
      if(int.TryParse(Val(d,"vol"),out iv)&&iv>=0)sysVol=iv;
      if(d.ContainsKey("muted"))sysMuted=True(d,"muted");
      if(napp!="")mediaAppName=napp;
      bool changed=track!=nt||artist!=na||playing!=np||shuffle!=ns;
      track=nt;artist=na;playing=np;shuffle=ns;
      if(d.ContainsKey("art"))SetMediaArtwork(Val(d,"art"));
      if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);
      StarkSyncMedia();StarkSyncTelemetry();
      if(!changed)return;
      L("Track").Text=track==""?"Apple Music":track+(artist==""?"":"  ·  "+artist);
      RefreshQuick();if(pane=="Apple Music"){double pos=Get<ScrollViewer>("Scroll").VerticalOffset;ShowPane(pane);Get<ScrollViewer>("Scroll").ScrollToVerticalOffset(pos);}return;
    }
    case "fatal":Error("Engine unavailable",Val(d,"reason")+" · Check the Mark II folder and click the orb to retry.");return;
    case "busy":Error("Jarvis is already running","Exit the older desktop app from its tray or stop Mark II in PowerShell. Click the orb to retry.");return;
    case "notice":if(pane!=""){Dismiss();}Notify(Val(d,"text"));if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);return;
    case "cleared":history.Clear();actionTrace.Clear();hudErrorMsg="";activeTask="Standby — awaiting directive";execProgress=0;message="";notice="";input.Clear();Dismiss();break;
    case "show":if(auroraEnabled&&!checking){ShowAuroraSurface(false);return;}if(!checking&&displayMode=="stark")ShowStark(skipBoot:true);else RestoreOrbOnly();return;
    case "hide":if(auroraEnabled&&!checking){ParkAuroraToTray();return;}ParkAllToTray();return;
    case "nav_hide":if(auroraEnabled&&(auroraPanelShown||auroraCompactShown||auroraIslandShown)){HandleAuroraNavHide();return;}HandleNavHide();return;
    case "nav_show":if(auroraEnabled&&lastNavAuroraSurface!=""){HandleAuroraNavShow();return;}HandleNavShow();return;
    case "toggle":{
      if(auroraEnabled&&!checking){HandleAuroraBridgeEvent(k,d);return;}
      bool starkShown=starkWin!=null&&starkWin.IsVisible&&starkWin.WindowState!=WindowState.Minimized;
      if(starkShown||(IsVisible&&WindowState==WindowState.Normal))ParkAllToTray();
      else if(!checking&&displayMode=="stark")ShowStark(skipBoot:true);
      else RestoreOrbOnly();
      return;
    }
  }
  Update();StarkSyncAll();if(auroraPanelWin!=null)HandleAuroraBridgeEvent(k,d);
 }
 static string Short(string t){t=t.Replace('\n',' ').Replace('\r',' ');return t.Length>144?t.Substring(0,140)+"…":t;}
 void Update(){
  bool busy=state=="speaking"||ring,live=mic&&voice=="ready",voiceWarm=voice=="starting"||voice=="loading";
  L("Status").Text=failed?"Offline":!ready?"Starting":provider=="offline"?"Local only":live?"Ready":voiceWarm?"Warming up":"Text mode";
  Get<Ellipse>("Dot").Fill=ColorOf(failed?"#F9AF94":ready?"#56E6BC":"#9BD5FF");
  L("Heading").Text=failed?error:!ready?"Starting Jarvis…":ring?"Alarm":state=="listening"?"Listening…":state=="thinking"?"Thinking…":state=="speaking"?"Speaking…":message!=""?"Jarvis":"How can I help?";
  L("Hint").Text=failed?message:!ready?"Connecting to Mark II":state=="listening"?"Go ahead, I’m listening.":message!=""?Short(message):live?(wake?"Say “Hey Jarvis” or click the orb to talk.":"Click the orb or press "+hotkey+" to talk."):voiceWarm?(String.IsNullOrEmpty(stt)?"Voice is warming up. You can type a command now.":Short("Voice: "+stt)):voice=="off"?"Type a command below.":(String.IsNullOrEmpty(stt)?"Voice is unavailable. Check your microphone or type below.":Short("Voice error: "+stt));
  if(notice!=""&&state=="idle"&&!failed)L("Hint").Text=notice;
  L("Hint").Cursor=message!=""&&!failed?Cursors.Hand:Cursors.Arrow;
  Get<Grid>("Orbit").ToolTip=failed?"Retry":busy?"Stop audio":"Click to talk";
  L("MicLabel").Text=!mic?"Mic off":live?"Mic on":!ready?"Microphone":voiceWarm?"Mic loading":voice=="off"?"Mic disabled":"Mic error";L("MicIcon").Text=mic?"\uE720":"\uEC54";
  L("VoiceLabel").Text=speak?"Read aloud on":"Read aloud off";L("VoiceIcon").Text=speak?"\uE767":"\uE74F";
  B("Speak").Foreground=ColorOf(speak?"#8ADFFF":"#B3BFD4");
  B("Stop").Visibility=busy?Visibility.Visible:Visibility.Collapsed;
  B("Send").IsEnabled=ready;B("Talk").IsEnabled=ready;B("Music").IsEnabled=ready;
  B("Mic").IsEnabled=ready||failed;
  B("Close").ToolTip=closeToTray&&HasTray?"Hide in system tray":"Quit Jarvis";
  B("Tray").IsEnabled=HasTray;
  L("Status").ToolTip=failed?error:gatewayPrimary?"OmniGPT selected for chat. Test it in Settings.":"Mark II engine status";
  B("Talk").ToolTip=busy?"Stop audio":live?"Click to talk  "+hotkey:"Check microphone status";
  RefreshQuick();UpdateOverlay();UpdateTray();
 }

 void Dismiss(){pane="";searchAction=null;Get<StackPanel>("Contents").Children.Clear();Get<StackPanel>("Actions").Children.Clear();Get<Grid>("Dashboard").IsEnabled=true;RefreshTimers();Get<Grid>("Shade").Visibility=Visibility.Collapsed;input.IsEnabled=true;input.Focus();}
 void Line(string t,bool strong=false){
  var b=new TextBox{Text=t,IsReadOnly=true,IsReadOnlyCaretVisible=false,FontSize=strong?15:14,FontWeight=strong?FontWeights.SemiBold:FontWeights.Normal,Foreground=ColorOf(strong?"#93DDFF":"#D4E2FA"),BorderThickness=new Thickness(0),TextWrapping=TextWrapping.Wrap,Padding=new Thickness(0),Margin=new Thickness(2,strong?9:4,12,4),Background=Brushes.Transparent};
  Get<StackPanel>("Contents").Children.Add(b);
 }
 Button ActionBtn(string title,Action cb,bool panel=false){
  var b=new Button{Content=title,Margin=new Thickness(3,5,3,3),FontSize=13,Padding=new Thickness(13,9,13,9),Background=ColorOf("#223653")};
  b.Click+=(s,e)=>cb();Get<StackPanel>(panel?"Contents":"Actions").Children.Add(b);return b;
 }
 void ShowPane(string name){
  pane=name;Get<Grid>("Dashboard").IsEnabled=false;RefreshTimers();input.IsEnabled=false;Get<Grid>("Shade").Visibility=Visibility.Visible;L("Title").Text=name;B("Back").Focus();
  Get<StackPanel>("Actions").Children.Clear();Get<StackPanel>("Contents").Children.Clear();
  if(name=="Actions")CommandMenu();
  else if(name=="New conversation"){
    Line("Clear the conversation and your draft on this laptop? This does not delete chats stored by an online provider.");
    ActionBtn("Cancel",Dismiss);
    ActionBtn("Start new chat",()=>Post("clear")).IsEnabled=ready;
  }
  else if(name==MobileTitle)MobilePanel();
  else if(name=="Pair tablet")PairPanel();
  else if(name==TabTitle)TabDashboard();
  else if(name==AlarmTitle)AlarmList();
  else if(name=="Link setup")SetupLink();
  else if(name=="Tablet alerts")AlertPrefs();
  else if(name=="Laptop alarm")AlarmForm();
  else if(name=="Remove alarm")ConfirmAlarm();
  else if(name=="Conversation"){
   if(history.Count==0)Line("Your commands and replies will appear here during this session.");
   foreach(var item in history)ChatRow(item[0],item[1]);
   ActionBtn("New conversation",NewConversation).IsEnabled=ready;
   Get<ScrollViewer>("Scroll").ScrollToEnd();
  }else if(name=="Settings"){
   Preferences();
  }else if(name=="OmniGPT"){GatewayPanel();
  }else if(name=="Engine"){
   Line((provider==""?"Mark II":CultureInfo.InvariantCulture.TextInfo.ToTitleCase(provider))+(model!=""?"   ·   "+model:""),true);
   Line((stt!=""?stt:"Speech recognition  ·  "+voice)+(hotkey!=""&&voice=="ready"?"   ·   "+hotkey+" to talk":""));
   Line("Installation",true);Line(root==""?"Select the folder containing main.py and .venv.":root);
   Line("Changing the mic reconnects Mark II. The transcript stays visible, but Jarvis starts a new conversation. Phone remote is off.");
   ActionBtn("Create desktop shortcut",DesktopLink,true);
   ActionBtn("Settings",()=>ShowPane("Settings"));
   ActionBtn("Choose folder",Choose);
   ActionBtn("Restart engine",()=>{Dismiss();Start();});
  }else if(name=="Apple Music"){
   Line(track==""?"No active Apple Music track":track,true);
   Line(track==""?"Play a song in Apple Music, then use these controls.":artist+(playing?"  ·  Playing":"  ·  Paused"));
   PrefTitle("Your library");
   PairTiles("\uE8B1","Shuffle DHH","Start from the playlist",()=>MusicRequest("shuffle my DHH playlist"),
             "\uE8FD","Find playlists","Read the Apple Music sidebar",()=>MusicRequest("show my playlists"));
   PairTiles("\uE189","Favourite Songs","Open in Apple Music",()=>MusicRequest("open favourite songs"),
             "\uE8EC","Recently Added","Browse your library",()=>MusicRequest("open recently added"));
   Caption("Say “shuffle my DHH playlist” or “play my Gold playlist”. Keep Apple Music in front while Jarvis checks the controls.");
   AppleLibrary();
   ActionBtn("Previous",()=>Post("music","","previous")).IsEnabled=track!="";
   ActionBtn(playing?"Pause":"Play",()=>Post("music","","toggle")).IsEnabled=track!="";
   ActionBtn("Next",()=>Post("music","","next")).IsEnabled=track!="";
   ActionBtn(shuffle?"Shuffle on":"Shuffle",()=>Post("music","","shuffle")).IsEnabled=track!="";
  }
  if(name!="Conversation")Get<ScrollViewer>("Scroll").ScrollToTop();
 }
 void Capture(string file){
  main.UpdateLayout();var rt=new RenderTargetBitmap(1260,1023,144,144,PixelFormats.Pbgra32);rt.Render(main);
  var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(rt));using(var f=File.Create(file))png.Save(f);
 }
 void Check(){
  try{
   if(history.Count<2||history[0][1]!="time")throw new Exception("Missing command");
   File.WriteAllText("verified.txt",message);
   Capture("response.png");ShowPane("Conversation");Capture("chat.png");Dismiss();
   ShowPane("Settings");Capture("settings.png");Dismiss();ShowPane("Apple Music");Capture("music.png");Dismiss();
   // Preview uses the main screen with synthetic microphone readiness. No audio access.
   Receive(new Dict{{"type","music_library"},{"names",new object[]{"DHH","Gold","Get Up!"}}});
   if(playlistNames.Count!=3)throw new Exception("Music library controls");
   Capture("Library.png");playlistNames.Clear();Dismiss();
   ShowPane("OmniGPT");Capture("Gateway.png");Dismiss();
   history.Clear();message="";voice="ready";wake=true;mic=true;Update();
   Capture("Jarvis-5.png");
   AssertUI(B("Dhh").IsEnabled&&B("FocusTimer").IsEnabled,"Home controls");
   AssertUI(Assembly.GetExecutingAssembly().GetName().Version.Major==6,"Version metadata");
   ShowPane("Actions");Capture("Actions.png");
   AssertUI(!animation.IsEnabled,"Pause animation behind panels");searchAction.Text="DHH";Capture("Filter.png");
   var filterList=(StackPanel)((ScrollViewer)Options.Children[1]).Content;
   AssertUI(filterList.Children.Count==1&&filterList.Children[0] is Button,"Search commands");
   Dismiss();
   var focusTest=new Dict{{"id","abc"},{"kind","timer"},{"label","Focus"},{"stamp",((DateTime.UtcNow-new DateTime(1970,1,1,0,0,0,DateTimeKind.Utc)).TotalSeconds+1499).ToString(CultureInfo.InvariantCulture)}};
   alarmRows.Add(focusTest);RefreshFocus();
   AssertUI(L("TimerText").Text.Contains(":")&&clockTick.IsEnabled,"Live countdown");
   Receive(new Dict{{"type","music"},{"title","Softly"},{"artist","Karan Aujla"},{"playing",true},{"shuffle",true}});
   AssertUI(B("PlayPause").Visibility==Visibility.Visible,"Music shortcut");
   Capture("Playing.png");alarmRows.Clear();RefreshFocus();
   AssertUI(!clockTick.IsEnabled,"Timer stopped");
   input.Text="test draft";NewConversation();AssertUI(pane=="New conversation","Clear guard");Dismiss();
   AssertUI(input.Text=="test draft","Cancel keeps draft");input.Clear();
   Receive(new Dict{{"type","state"},{"state","listening"}});Receive(new Dict{{"type","level"},{"value",.78}});Tick();
   if(L("Heading").Text!="Listening…"||pulse<=0)throw new Exception("Audio display");
   Receive(new Dict{{"type","state"},{"state","speaking"}});
   if(B("Stop").Visibility!=Visibility.Visible)throw new Exception("Stop control");
   Float();Restore();if(art.Parent!=Get<Grid>("Orbit"))throw new Exception("Mini view");
   TestGalaxy();CheckBackground();
  }catch(Exception ex){exiting=true;Fail(ex);Application.Current.Shutdown(3);}
 }
}
static class Points{
 public static Point ToPoint(this System.Drawing.Point p){return new Point(p.X,p.Y);}
}




