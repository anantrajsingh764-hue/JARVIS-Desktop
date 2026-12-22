using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using System.Threading;
using System.IO;
using Forms=System.Windows.Forms;
using Gdi=System.Drawing;
using IOPath=System.IO.Path;
using Dict=System.Collections.Generic.Dictionary<string,object>;
using System.Globalization;
using System.Runtime.InteropServices;

partial class JarvisOrb {
 bool inTray,boot,exiting,sessionAwake,leavingByVoice,trayTipShown,navHidden,navWasInTray;
 bool closeToTray=true,acceptedStartup,manualPin;
 string mode="wake";
 int orbSize=138;
 double posX=-1,posY=-1;
 int activityId;
 EventWaitHandle activateEvent,legacyEvent;
 RegisteredWaitHandle activeWait,legacyWait;
 Forms.NotifyIcon tray;
 Forms.ContextMenuStrip trayMenu;
 Forms.ToolStripMenuItem trayStatus,trayMic,traySpeak,traySilence,trayPin,trayWake,trayHide,trayPark;
 Gdi.Icon[] icons;
 int iconIndex=-1;
 TextBlock capsule;
 Border capsuleBg;
 bool HasTray {get{return checking||tray!=null&&tray.Visible;}}
 // Never restore a legacy window from a wake, duplicate launch or close event.
 void TrayOnly632(){
  if(closing||exiting)return;
  Stop54();manualPin=false;mode="never";sessionAwake=false;inTray=true;
  auroraEnabled=false;
  if(IsVisible)Hide();
  if(bubble!=null&&bubble.IsVisible)bubble.Hide();
  if(starkWin!=null&&starkWin.IsVisible){SetStarkRendering(false);starkWin.Hide();}
  ParkAuroraToTray();RefreshTimers();
 }
 void BindOpen(){
  activateEvent=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\JarvisOrb-v50-open");
  legacyEvent=new EventWaitHandle(false,EventResetMode.AutoReset,@"Local\JarvisOrb-show");
  WaitOrTimerCallback open=(o,t)=>{if(!closing)Dispatcher.BeginInvoke(new Action(Restore));};
  activeWait=ThreadPool.RegisterWaitForSingleObject(activateEvent,open,null,-1,false);
  legacyWait=ThreadPool.RegisterWaitForSingleObject(legacyEvent,open,null,-1,false);
 }
 void ReadBackground(Dict d){
  if(d.ContainsKey("closeToTray"))closeToTray=True(d,"closeToTray");
  acceptedStartup=True(d,"acceptedStartup");trayTipShown=True(d,"trayTipShown");
  string m=Val(d,"mode");if(m=="wake"||m=="never"||m=="always")mode=m;
  int n;if(int.TryParse(Val(d,"orbSize"),out n)&&(n==104||n==138||n==180))orbSize=n;
  double x,y;
  if(double.TryParse(Val(d,"posX"),NumberStyles.Float,CultureInfo.InvariantCulture,out x)&&
     double.TryParse(Val(d,"posY"),NumberStyles.Float,CultureInfo.InvariantCulture,out y)&&
     x>=0&&y>=0&&x<100000&&y<100000){posX=x;posY=y;}
 }
 void ToggleMic(){
  if(closing||(!ready&&!failed))return;
  mic=!mic;Save();Start(true);
 }
 void Quit(){
  if(closing)return;
  exiting=true;Close();
 }
 void ShutDown(){
  if(closing)return;
  closing=true;exiting=true;StopWatcher();activityId++;
  clockTick.Stop();animation.Stop();poll.Stop();
  if(activeWait!=null)activeWait.Unregister(null);
  if(legacyWait!=null)legacyWait.Unregister(null);
  if(activateEvent!=null)activateEvent.Dispose();
  if(legacyEvent!=null)legacyEvent.Dispose();
  if(tray!=null){tray.Visible=false;tray.Dispose();tray=null;}
  if(trayMenu!=null)trayMenu.Dispose();
  if(icons!=null)foreach(var ico in icons)if(ico!=null)ico.Dispose();
  if(bubble!=null)bubble.Close();
  SetStarkRendering(false);if(starkWin!=null){try{starkWin.Close();}catch{}starkWin=null;}
  Dispose54();ShutdownAurora();
  StopEngine();
 }
 void RefreshTimers(){
  if(closing)return;
  bool screen=IsVisible&&WindowState!=WindowState.Minimized;
  RefreshFocus();
  bool visible=(screen&&pane=="")||(bubble!=null&&bubble.IsVisible);
  int fpsDelay=state=="idle"&&!ring&&!callFlash?(screen?50:67):33;
  if(animation.Interval.TotalMilliseconds!=fpsDelay)animation.Interval=TimeSpan.FromMilliseconds(fpsDelay);
  if(visible&&(!quiet||checking))animation.Start();else{animation.Stop();if(visible)Tick();}
  if(screen)poll.Start();else poll.Stop();
  if(!visible){level=0;pulse=0;}
 }
 void Activity(){
  int stamp=++activityId;
  if(state=="offline"){leavingByVoice=true;sessionAwake=false;return;}
  // Only a listen event (wake word or push-to-talk) can raise a transient orb.
  if(state=="listening")sessionAwake=true;
  if(sessionAwake&&state=="idle"){
   Later(1350,()=>{
    if(closing||stamp!=activityId||state!="idle")return;
    sessionAwake=false;UpdateOverlay();
   });
  }
 }
 string StatusName(){
   return failed?"Engine offline":!ready?"Starting":ring?"Alarm":state=="listening"?"Listening":state=="speaking"?"Speaking":state=="thinking"?"Thinking":
    !mic?"Mic off":voice=="ready"?(wake?"Ready":"Push to talk"):(voice=="starting"||voice=="loading")?"Warming up":voice=="off"?"Text mode":"Mic unavailable";
 }
 void Balloon(string title,string text){
  // Background notifications stay out of the desktop.
 }
 void Park(){
  if(!checking){TrayOnly632();return;}
  if(closing)return;
  if(!HasTray){WindowState=WindowState.Minimized;return;}
  if(pane!="")Dismiss();
  inTray=true;
  if(IsVisible)Hide();
  UpdateOverlay();UpdateTray();
  if(!trayTipShown&&!checking){
   trayTipShown=true;Save();
   Balloon("Jarvis is in the system tray","Click the tray icon to reopen Jarvis. Right-click for microphone controls and Quit.");
  }
 }
 void Float(){
  if(!checking){TrayOnly632();return;}
  if(!HasTray){Notify("The tray icon is unavailable. Minimize Jarvis instead.");return;}
  manualPin=true;Park();
 }
 void BackgroundMode(string value,bool park){
  if(!checking){if(park)TrayOnly632();return;}
  mode=value;manualPin=false;Save();
  if(park&&auroraEnabled&&!checking){Stop54();ParkAuroraToTray();if(value=="always")Show61("compact");}
  else if(park)Park();else{UpdateOverlay();UpdateTray();}
 }
  void Restore(){
  if(!checking){if(full54&&!hidden54)Enter54();return;}
   if(full54){Enter54();return;}
   if(closing)return;
   if(!checking&&auroraEnabled){ShowAuroraSurface(false);if(auroraMode=="compact")SetAuroraMode("expanded",false);return;}
   if(!checking&&displayMode=="stark"){ShowStark(skipBoot:true);return;}
   RestoreOrbOnly();
  }
 void MoveOverlay(){
  if(bubble==null)return;
  var a=SystemParameters.WorkArea;
  bubble.Width=orbSize;bubble.Height=orbSize+22;
  if(checking){bubble.Left=-20000;return;}
  bubble.Left=Math.Max(a.Left,Math.Min(a.Right-bubble.Width,posX<0?a.Right-bubble.Width-24:posX));
  bubble.Top=Math.Max(a.Top,Math.Min(a.Bottom-bubble.Height,posY<0?a.Bottom-bubble.Height-24:posY));
 }
 void UpdateOverlay(){
  if(!checking){if(bubble!=null&&bubble.IsVisible)bubble.Hide();RefreshTimers();return;}
  if(closing)return;
  bool show=!navHidden&&inTray&&(manualPin||mode=="always"||(mode=="wake"&&((sessionAwake&&mic&&!failed)||callFlash)));
  if(show){
   EnsureOrbDecorated();
   StartOrbArt();
   if(bubble==null)CreateBubble();
   if(art.Parent!=mini){
    Get<Grid>("Orbit").Children.Remove(art);
    mini.Children.Add(art);
   }
   capsule.Text=callFlash?"Incoming call":StatusName();
   capsule.Foreground=ColorOf(callFlash?"#7CFFB1":failed?"#FFC1AC":state=="listening"?"#86F6EB":state=="speaking"?"#D4C7FF":"#D4EAFF");
   if(callRing!=null)callRing.Visibility=callFlash?Visibility.Visible:Visibility.Collapsed;
   if(!bubble.IsVisible){
    MoveOverlay();
    if(!quiet&&!checking)bubble.BeginAnimation(OpacityProperty,new DoubleAnimation(0,1,TimeSpan.FromMilliseconds(145)));
    bubble.Show();
   }
  }else if(bubble!=null&&art.Parent==mini){
   bubble.Hide();
   mini.Children.Remove(art);
   Get<Grid>("Orbit").Children.Add(art);
  }
  RefreshTimers();
 }
 void CreateBubble(){
  bubble=new Window{Title="JARVIS Orb · Mini",Topmost=true,ShowActivated=false,ShowInTaskbar=false,WindowStyle=WindowStyle.None,
    ResizeMode=ResizeMode.NoResize,AllowsTransparency=true,Background=Brushes.Transparent,WindowStartupLocation=WindowStartupLocation.Manual};
  if(checking)bubble.Opacity=0;
  var shell=new Grid{Background=Brushes.Transparent,Cursor=Cursors.Hand};
  mini=new Grid{Width=352,Height=352,Background=Brushes.Transparent};
  shell.Children.Add(new Viewbox{Child=mini,Margin=new Thickness(0,0,0,22)});
  capsule=new TextBlock{FontFamily=new FontFamily("Segoe UI"),FontSize=11.5,FontWeight=FontWeights.SemiBold,
    TextAlignment=TextAlignment.Center,TextTrimming=TextTrimming.CharacterEllipsis};
  capsuleBg=new Border{CornerRadius=new CornerRadius(13),HorizontalAlignment=HorizontalAlignment.Center,
   VerticalAlignment=VerticalAlignment.Bottom,Padding=new Thickness(11,4,11,5),Background=ColorOf("#EE0C1832"),
   BorderBrush=ColorOf("#605883BB"),BorderThickness=new Thickness(1),Child=capsule};
  shell.Children.Add(capsuleBg);
  bubble.Content=shell;
  bubble.ToolTip="Click to talk or silence. Drag to move. Right-click for options.";
  Point down=new Point();
  shell.MouseLeftButtonDown+=(s,e)=>{down=Forms.Cursor.Position.ToPoint();shell.CaptureMouse();};
  shell.MouseMove+=(s,e)=>{
   if(shell.IsMouseCaptured&&e.LeftButton==MouseButtonState.Pressed&&(Forms.Cursor.Position.ToPoint()-down).Length>5){
    shell.ReleaseMouseCapture();
    try{bubble.DragMove();posX=bubble.Left;posY=bubble.Top;Save();}catch(InvalidOperationException){}
   }
  };
  shell.MouseLeftButtonUp+=(s,e)=>{if(shell.IsMouseCaptured){shell.ReleaseMouseCapture();Talk();}};
  var menu=new ContextMenu();shell.ContextMenu=menu;
  foreach(string label in new[]{"Open Jarvis","Talk","Silence","Show only on wake","Hide orb","Quit Jarvis"}){
   var item=new MenuItem{Header=label};
   item.Click+=(s,e)=>{
    if(label=="Open Jarvis")Restore();else if(label=="Talk")Talk();else if(label=="Silence")Post("silence");
    else if(label=="Show only on wake")BackgroundMode("wake",true);else if(label=="Hide orb")BackgroundMode("never",true);else Quit();
   };
   menu.Items.Add(item);
  }
  bubble.Closing+=(s,e)=>{if(!closing){e.Cancel=true;Dispatcher.BeginInvoke(new Action(Restore));}};
 }
 [DllImport("user32.dll")]static extern bool DestroyIcon(IntPtr handle);
 static Gdi.Icon Symbol(string accent){
  using(var bmp=new Gdi.Bitmap(48,48)){
   using(var g=Gdi.Graphics.FromImage(bmp)){
    g.SmoothingMode=Gdi.Drawing2D.SmoothingMode.AntiAlias;
    using(var inner=new Gdi.SolidBrush(Gdi.Color.FromArgb(15,26,64)))g.FillEllipse(inner,2,2,44,44);
    using(var gradient=new Gdi.Drawing2D.LinearGradientBrush(new Gdi.Point(4,5),new Gdi.Point(42,43),
      Gdi.Color.FromArgb(89,237,255),Gdi.Color.FromArgb(166,117,255))){
     using(var pen=new Gdi.Pen(gradient,4))g.DrawEllipse(pen,3,3,41,41);
    }
    using(var bars=new Gdi.Pen(Gdi.Color.White,4)){
      bars.StartCap=bars.EndCap=Gdi.Drawing2D.LineCap.Round;
      for(int i=-1;i<=1;i++){int amplitude=i==0?10:5;g.DrawLine(bars,23+7*i,23-amplitude,23+7*i,23+amplitude);}
    }
    using(var dot=new Gdi.SolidBrush(Gdi.ColorTranslator.FromHtml(accent))){g.FillEllipse(Gdi.Brushes.Black,29,29,19,19);g.FillEllipse(dot,31,31,15,15);}
   }
   IntPtr h=bmp.GetHicon();
   try{using(var tmp=Gdi.Icon.FromHandle(h))return (Gdi.Icon)tmp.Clone();}finally{DestroyIcon(h);}
  }
 }
 Forms.ToolStripMenuItem Entry(string label,Action cb){
   var entry=new Forms.ToolStripMenuItem(label);
   if(cb!=null)entry.Click+=(s,e)=>Dispatcher.BeginInvoke(new Action(()=>{if(!closing)cb();}));
   trayMenu.Items.Add(entry);return entry;
 }
 void CreateTray(){
  try{
   icons=new[]{Symbol("#61E9B9"),Symbol("#FFBC79"),Symbol("#88CEFF"),Symbol("#FF798B")};
   trayMenu=new Forms.ContextMenuStrip{ShowImageMargin=false,ShowCheckMargin=true};
   trayStatus=Entry("JARVIS FUSION 6.5.1",null);trayStatus.Enabled=false;
   if(checking){
   Entry("Open Aurora Panel",()=>{auroraEnabled=true;SaveAuroraPrefs();ShowAuroraSurface(false);SetAuroraMode("expanded",false);});
   Entry("Compact Floating Orb",()=>{auroraEnabled=true;SaveAuroraPrefs();ShowAuroraSurface(false);SetAuroraMode("compact",false);});
   Entry("Reset Orb Position",ResetAuroraPosition);
   }
   Entry("Stark Fullscreen Mode",Enter54);
   Entry("Music Studio",()=>ShowStudio("Music"));
   Entry("Lighting Studio",()=>ShowStudio("Lighting"));
   Entry("Mini-player",()=>Float651("Music"));
   Entry("Floating light controller",()=>Float651("Lighting"));
   if(checking)Entry("Legacy Floating Orb",()=>{Stop54();auroraEnabled=false;ParkAuroraToTray();inTray=false;SwitchDisplayMode("orb");});
   trayPark=Entry("Hide in tray",()=>{if(!checking){TrayOnly632();return;}Stop54();manualPin=false;if(auroraEnabled)ParkAuroraToTray();else ParkAllToTray();});
   trayMenu.Items.Add(new Forms.ToolStripSeparator());
   traySpeak=Entry("Talk now",Talk);
   trayMic=Entry("Mute microphone",ToggleMic);
   traySilence=Entry("Silence Jarvis",()=>Post("silence"));
   trayMenu.Items.Add(new Forms.ToolStripSeparator());
   if(checking){
   trayWake=Entry("Show only on wake",()=>BackgroundMode("wake",true));
   trayPin=Entry("Pin floating orb",()=>BackgroundMode("always",true));
   trayHide=Entry("Keep orb hidden",()=>{if(mode=="never"&&!manualPin){BackgroundMode("wake",false);Restore();}else BackgroundMode("never",true);});
   trayMenu.Items.Add(new Forms.ToolStripSeparator());
   Entry("Galaxy Tab S10 Lite",()=>{Restore();ShowPane(MobileTitle);});
   Entry("Alarms and timers",()=>{Restore();ShowPane(AlarmTitle);});
   Entry("Settings",()=>Show61("settings"));
   Entry("Cortex Centre",()=>Show61("world"));
   }
   Entry("Restart engine",()=>Start());
   Entry("Quit Jarvis",Quit);
   tray=new Forms.NotifyIcon{Icon=icons[2],Text="JARVIS",ContextMenuStrip=trayMenu};
   tray.MouseClick+=(s,e)=>{if(e.Button==Forms.MouseButtons.Left)Dispatcher.BeginInvoke(new Action(()=>{if(checking)Restore();else Enter54();}));};
   tray.BalloonTipClicked+=(s,e)=>Dispatcher.BeginInvoke(new Action(Restore));
   if(!checking)tray.Visible=true;
   UpdateTray();
  }catch(Exception ex){
    if(checking)throw;
    if(tray!=null){tray.Dispose();tray=null;}
    B("Float").IsEnabled=false;B("Tray").IsEnabled=false;
    B("Close").ToolTip="Quit Jarvis";
    Notify("Tray unavailable. Use minimize to keep Jarvis running. "+ex.GetType().Name);
  }
 }
 void UpdateTray(){
  if(tray==null||closing)return;
  string info="JARVIS FUSION 6.5.1  \u00B7  "+(callFlash?"Incoming call":StatusName());
  if(tray.Text!=info){tray.Text=info;trayStatus.Text=info;}
  int n=failed?3:!ready?2:!mic||voice.Contains("error")||voice=="off"?1:state=="idle"&&voice=="ready"?0:2;
  if(iconIndex!=n){iconIndex=n;tray.Icon=icons[n];}
  trayPark.Enabled=full54||!inTray||manualPin;
  trayMic.Enabled=ready||failed;trayMic.Text=mic?"Turn microphone off":"Turn microphone on";
  traySpeak.Enabled=ready&&mic&&voice=="ready"&&!ring&&state!="speaking";
  traySilence.Enabled=ready;
  if(!checking)return;
  trayPin.Checked=manualPin||mode=="always";
  trayWake.Checked=!manualPin&&mode=="wake";trayHide.Checked=!manualPin&&mode=="never";
 }
}



