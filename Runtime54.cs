using System;
using System.Diagnostics;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Input;
using System.Windows.Threading;
using System.Runtime.InteropServices;
using Forms=System.Windows.Forms;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 [DllImport("user32.dll")]static extern bool SetWindowDisplayAffinity(IntPtr h,uint flags);
 [DllImport("user32.dll")]static extern bool RegisterHotKey(IntPtr h,int id,uint mod,uint vk);
 [DllImport("user32.dll")]static extern bool UnregisterHotKey(IntPtr h,int id);
 [DllImport("user32.dll")]static extern bool SetWindowPos(IntPtr h,IntPtr z,int x,int y,int w,int height,uint flags);
 DispatcherTimer frames54=new DispatcherTimer(DispatcherPriority.Background),saveTimer54=new DispatcherTimer();
 Stopwatch watch54=Stopwatch.StartNew();
 double lastFrame54,startTime54,lastUi54,lastMedia54,lag54;
 IntPtr handle54;bool shortcut54,excluded54,degraded54;
 static readonly Color[] fusionColors={Colors.DeepSkyBlue,Colors.Cyan,Colors.RoyalBlue,Colors.LightCyan,Colors.Crimson,Colors.MediumPurple,Colors.MediumSpringGreen,Colors.Silver};
 double Opt54(string key,double fallback){double value;return opts.TryGetValue(key,out value)?value:fallback;}
 bool Reduced54{get{return Opt54("Reduced motion",SystemParameters.ClientAreaAnimation?0:1)>0;}}
 void DelaySave54(){saveTimer54.Stop();saveTimer54.Start();}
 string screenTarget54="";
 DispatcherTimer studyWatch54=new DispatcherTimer{Interval=TimeSpan.FromSeconds(1)};
 void Setup54(){
  Watch541();Read54();studyWatch54.Tick+=(s,e)=>{if(journal.since!=0&&!full54)UpdateStudy54();Suggest541();if(full54&&!hidden54&&centre.WindowState!=WindowState.Minimized)UpdateCards541();};studyWatch54.Start();
  saveTimer54.Interval=TimeSpan.FromMilliseconds(500);saveTimer54.Tick+=(s,e)=>{saveTimer54.Stop();Save54();};
  frames54.Tick+=(s,e)=>Tick54();
  handle54=new WindowInteropHelper(this).EnsureHandle();
  HwndSource.FromHwnd(handle54).AddHook(Hook54);Bind54();
  Microsoft.Win32.SystemEvents.DisplaySettingsChanged+=Display54;
  auroraEnabled=checking;
 }
 void Bind54(){
  UnregisterHotKey(handle54,61);
  if(!checking&&!RegisterHotKey(handle54,61,0x4003,(uint)Opt54("Palette key",75)))Log541("Palette shortcut busy");
  UnregisterHotKey(handle54,54);shortcut54=RegisterHotKey(handle54,54,0x4003,(uint)(111+Opt54("Ctrl + Alt + F",11)));
 }
 IntPtr Hook54(IntPtr hwnd,int msg,IntPtr w,IntPtr l,ref bool handled){
  if(msg==786&&w.ToInt32()==61){handled=true;Show61("palette");}
  if(msg==786&&w.ToInt32()==54){handled=true;if(full54)Leave54("");else Enter54();}
  return IntPtr.Zero;
 }
 void Display54(object s,EventArgs e){Dispatcher.BeginInvoke(new Action(()=>{if(full54&&!hidden54)Place54();}));}
 void Place54(){
  if(checking&&preview54){centre.ShowInTaskbar=false;centre.Left=-24000;centre.Top=-22000;centre.Width=960;centre.Height=540;return;}
  var all=Forms.Screen.AllScreens;
  int index=(int)Opt54("Monitor",0)-1;
  var bounds=(index>=0&&index<all.Length?all[index]:Forms.Screen.FromPoint(Forms.Cursor.Position)).Bounds;
  SetWindowPos(new WindowInteropHelper(centre).Handle,IntPtr.Zero,bounds.X,bounds.Y,bounds.Width,bounds.Height,0x14);
  board.Width=Math.Max(1600,900.0*bounds.Width/bounds.Height);board.Height=Math.Max(900,1600.0*bounds.Height/bounds.Width);
 }
 void Enter54(){
  if(closing||exiting||navHidden||hidden54)return;
  if(full54){centre.BeginAnimation(OpacityProperty,null);centre.Opacity=1;centre.WindowState=WindowState.Normal;if(!centre.IsVisible)centre.Show();Place54();if(!preview54)centre.Activate();return;}
  if(checking)InitAuroraWindows();
  if(centre==null){
   Build54();
   centre=new Window{Title="JARVIS 6.5.1   /   STARK",WindowStyle=WindowStyle.None,ResizeMode=ResizeMode.NoResize,WindowStartupLocation=WindowStartupLocation.Manual,Background=ColorOf("#020B14"),Content=new Viewbox{Child=board},ShowActivated=false};
   centre.PreviewKeyDown+=(s,e)=>{
    if((e.Key==Key.F11||(e.Key==Key.System&&e.SystemKey==Key.F11))&&(Keyboard.Modifiers&(ModifierKeys.Control|ModifierKeys.Alt))==(ModifierKeys.Control|ModifierKeys.Alt)){e.Handled=true;Leave54("");return;}
    if(e.Key==Key.Escape){e.Handled=true;if(sheet!=null&&sheet.Visibility==Visibility.Visible)Layout54(preset54);else Leave54("");return;}
    if(e.Key==Key.F11){e.Handled=true;Leave54("");}
   };
   centre.Closing+=(s,e)=>{if(!closing&&!exiting){e.Cancel=true;Dispatcher.BeginInvoke(new Action(()=>Leave54("")));}};
   centre.StateChanged+=(s,e)=>{if(centre.WindowState==WindowState.Minimized){frames54.Stop();NotifyBridgeHudVis(false);if(!checking)Dispatcher.BeginInvoke(new Action(()=>{if(full54&&centre.WindowState==WindowState.Minimized)TrayOnly632();}));}else if(full54&&!hidden54){NotifyBridgeHudVis(true);frames54.Start();}};
   var h=new WindowInteropHelper(centre).EnsureHandle();
   excluded54=!Option("Expose STARK",false)&&SetWindowDisplayAffinity(h,17);
  }
  previous54=auroraMode;ParkAuroraToTray();auroraEnabled=checking;inTray=false;UpdateTray();
  if(IsVisible)Hide();if(bubble!=null)bubble.Hide();
  if(starkWin!=null){SetStarkRendering(false);starkWin.Hide();}
  full54=true;hidden54=false;Layout54("Command");
  Place54();centre.WindowState=WindowState.Normal;centre.Show();if(!preview54)centre.Activate();
  NotifyBridgeHudVis(true);if(!checking)Post("music");Refresh54();if(ready&&!checking)LoadBrief541(false);
  lastFrame54=startTime54=watch54.Elapsed.TotalSeconds;
  if(!Reduced54&&Opt54("Entrance",1)>0)centre.BeginAnimation(OpacityProperty,new DoubleAnimation(0,1,TimeSpan.FromSeconds(.28)));
  frames54.Interval=TimeSpan.FromMilliseconds(16);frames54.Start();
 }
 void Stop54(){
  full54=false;hidden54=false;frames54.Stop();
  navHidden=false;
  if(centre!=null){centre.Hide();centre.BeginAnimation(OpacityProperty,null);}
 }
 void Leave54(string target){
  if(!checking){TrayOnly632();return;}
  if(!full54&&target=="")return;
  Action finish=()=>{
   Stop54();auroraEnabled=true;auroraMode=target==""?previous54:target;
   ShowAuroraSurface(false);if(target!="")SetAuroraMode(target,false);
  };
  if(full54&&!hidden54&&centre.WindowState!=WindowState.Minimized&&!Reduced54&&target==""){
   var fade=new DoubleAnimation(centre.Opacity,0,TimeSpan.FromSeconds(.19));
   fade.Completed+=(s,e)=>{if(full54)finish();};centre.BeginAnimation(OpacityProperty,fade);
  }else finish();
 }
 DateTime lastLevel54;
 bool Dispatch54(string k,Dict d){
  if(StudioEvent(k,d))return true;
  if(k=="mode54"&&Val(d,"token")!=""){
   string target=Val(d,"target"),token=Val(d,"token");
   bool started=false;
   try{started=Show61(target);}catch{Log541("Display transition failed");}
   Dispatcher.BeginInvoke(DispatcherPriority.Loaded,new Action(()=>{
    try{Write(js.Serialize(new{kind="ui_result61",token,result=started&&Visible61(target)?target:"unavailable"}));}catch{}
   }));return true;
  }
  if(k=="mode54"){
   string modeName=Val(d,"mode");
   if(modeName=="stark")Enter54();
   else if(modeName=="brief"||modeName=="evening"){Enter54();LoadBrief541(false);Brief541(modeName=="evening");}
   else if(modeName=="study"){Enter54();StudyPlan541(true);}
   else if(modeName=="cortex"){Enter54();Cortex60("world",true);}
   else Leave54(modeName=="exit"?"":modeName);return true;
  }
  if(k=="study54"){
   int n;int.TryParse(Val(d,"mins"),out n);
   string result=Study54(Val(d,"action"),n,Val(d,"subject"),Val(d,"chapter"));
   try{Write(js.Serialize(new{kind="study_result",token=Val(d,"token"),result}));}catch{}
   return true;
  }
  if(k=="level"){lastLevel54=DateTime.UtcNow;if(!d.ContainsKey("bands"))hasLatestBands=false;}
  if(k=="music"){album54=Val(d,"album");mediaAppName=Val(d,"app");artTime54=DateTime.UtcNow;}
  if(!full54)return false;
  if(k=="tool"&&Val(d,"app")!="")screenTarget54=Val(d,"app");
  if(k=="nav_hide"){NotifyBridgeHudVis(false);frames54.Stop();hidden54=true;navHidden=true;centre.Hide();return true;}
  if(k=="nav_show"){if(hidden54){hidden54=false;navHidden=false;NotifyBridgeHudVis(true);Place54();centre.Show();frames54.Start();}return true;}
  if(k=="show")return true;
  if(k=="hide"||k=="toggle"){if(checking){Stop54();ParkAuroraToTray();}else TrayOnly632();return true;}
  return false;
 }
 void Dispose54(){
  studioTimer.Stop();foreach(var window in floating.Values)window.Close();
  if(checking)return;
  Microsoft.Win32.SystemEvents.DisplaySettingsChanged-=Display54;
  UnregisterHotKey(handle54,61);
  if(shortcut54)UnregisterHotKey(handle54,54);
  pulse541.Stop();studyWatch54.Stop();saveTimer54.Stop();frames54.Stop();Save54();if(centre!=null)centre.Close();
 }
 double qualityChange541;
 void Tick54(){
  if(preview54){benchFrames54++;latestBandsAt=DateTime.UtcNow;hasLatestBands=true;for(int i=0;i<32;i++)latestAudioBands[i]=state=="idle"?0:(float)(.4+.3*Math.Sin(i+benchFrames54*.4));}
  double t=watch54.Elapsed.TotalSeconds,dt=Math.Min(.16,t-lastFrame54);lastFrame54=t;
  if(t-lastUi54>.2){Refresh54();lastUi54=t;}
  if(!preview54&&ready&&t-lastMedia54>(playing?4:7)){Post("music");lastMedia54=t;}
  string vs=ready?EffectiveVisualState():failed?"error":"disconnected";
  bool idle=vs=="idle"||vs=="muted"||vs=="disconnected"||preset54=="Ambient";
  bool saver=Opt54("Battery saver",0)>0||Forms.SystemInformation.PowerStatus.PowerLineStatus==Forms.PowerLineStatus.Offline;
  double intro=Reduced54||Opt54("Entrance",1)==0?1:Math.Min(1,(t-startTime54)/1.35);
  int fps=(int)Math.Min(Opt54("Maximum FPS",45),Reduced54?10:intro<1?45:idle?15:saver?22:Opt54("High quality",0)>0?60:40);
  lag54=.96*lag54+.04*dt*fps;
  if(!Option("Automatic quality"))degraded54=false;
  else if(lag54>1.35&&!degraded54){degraded54=true;qualityChange541=t;}
  else if(degraded54&&lag54<1.08&&t-qualityChange541>30){degraded54=false;qualityChange541=t;}
  double delay=Math.Max(8,1000.0/Math.Max(8,fps)-Math.Min(.018,Math.Max(0,(lag54-1)/fps))*1000);
  frames54.Interval=TimeSpan.FromMilliseconds(Math.Round(delay));
  if(body.Visibility==Visibility.Visible||preset54=="Music")Paint54(dt,vs,intro,saver||degraded54);
 }
 readonly ScaleTransform coreZoom541=new ScaleTransform();
 readonly TranslateTransform drift541=new TranslateTransform();
 void Paint54(double dt,string vs,double intro,bool low){
  try{
   bool music=vs=="music",react=!music||Opt54("Music reaction",1)>0;
   bool fresh=react&&(DateTime.UtcNow-latestBandsAt).TotalMilliseconds<350;
   core.accent=music&&Opt54("Album colours",1)>0&&currentAlbumBitmap!=null?artColor54:Opt54("Orb palette",0)>0?fusionColors[Math.Min(7,(int)Opt54("Orb palette",0))]:Opt54("Blue accent",0)>0?Colors.DeepSkyBlue:Color.FromRgb(0,229,255);
   core.speed=Opt54("Animation speed",1)*(preset54=="Ambient"?.32:1);
   core.rings=Opt54("Ring speed",1);core.glow=Opt54("Glow",1);core.gain=Opt54("Sensitivity",1);core.smooth=Opt54("Smoothing",.65);
   core.streams=(int)Opt54("Filaments",18)/(low?2:1);
   core.Density((int)Opt54("Particles",9000)/(low?3:1));
   core.Frame(dt,vs,fresh&&hasLatestBands?latestAudioBands:null,react&&(DateTime.UtcNow-lastLevel54).TotalMilliseconds<350?level:0,Reduced54,intro);
   if(coreBox54.RenderTransform!=coreZoom541){coreBox54.RenderTransformOrigin=new Point(.5,.5);coreBox54.RenderTransform=coreZoom541;dust54.RenderTransform=drift541;}
   coreZoom541.ScaleX=coreZoom541.ScaleY=Opt54("Core scale",1);
   grid54.Opacity=Opt54("Grid",1);back54.Opacity=Opt54("Atmosphere",1);
   drift541.Y=Reduced54||low?0:18*Math.Sin(watch54.Elapsed.TotalSeconds*.15);
   leftRail.Opacity=rightRail.Opacity=Math.Max(0,Math.Min(1,(intro-.63)*3));exchange.Opacity=intro;
  }catch(Exception){frames54.Stop();Notify("Graphics paused. Esc returns to the tray.");state54.Text="Graphics paused   /   Esc to return";}
 }
}

