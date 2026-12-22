using System;
using System.IO;
using System.Collections.Generic;
using System.Diagnostics;
using System.Speech.Synthesis;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media;
using System.Windows.Controls;
using System.Windows.Threading;
using System.Windows.Automation;
using Dict=System.Collections.Generic.Dictionary<string,object>;

partial class JarvisOrb{
 const string TabTitle="Galaxy Tab S10 Lite";
 const string AlarmTitle="Alarms and timers";
 bool watchLink,sayCalls=true,waAlerts,pauseForCall,lowPower=true,callFlash;
 int navTicket,callTicket,watchVersion,cycle,battery=-1;
 DateTime batteryAt,callAt,missAt,whatsAt,lowAt;
 bool hadCall,hadMissed,hadWhatsapp,lowNotified;
 string linkInfo="Open Phone Link to pair or check your tablet.";
 string lastEvent="";
 TextBlock connectionLabel,signalLabel;
 readonly DispatcherTimer linkClock=new DispatcherTimer();
 int reading;
 void ReadGalaxy(Dict d){
   watchLink=True(d,"watchLink");waAlerts=True(d,"waAlerts");pauseForCall=True(d,"pauseForCall");
   sayCalls=!d.ContainsKey("sayCalls")||True(d,"sayCalls");
   lowPower=!d.ContainsKey("lowPower")||True(d,"lowPower");
 }
 void ConfigureWatcher(){
   watchVersion++;
   linkClock.Stop();linkClock.Tick-=LinkTick;
   if(watchLink&&!checking){
    linkClock.Interval=TimeSpan.FromMilliseconds(2200);linkClock.Tick+=LinkTick;linkClock.Start();
   }else if(!watchLink){
    callFlash=false;callRing.Visibility=Visibility.Collapsed;callTicket++;hadCall=hadMissed=hadWhatsapp=false;UpdateOverlay();UpdateTray();
   }
 }
 void StopWatcher(){watchVersion++;navTicket++;callTicket++;linkClock.Stop();}
 void LinkTick(object sender,EventArgs e){ReadLink(true,cycle++%12==0);}
 void ReadLink(bool alerts,bool power){
  if(checking||closing||Interlocked.CompareExchange(ref reading,1,0)!=0)return;
  int version=watchVersion;
  Task.Run(()=>{
    try{
     var data=LinkAccess.Read(alerts,power);
     Dispatcher.BeginInvoke(new Action(()=>{
       if(!closing&&version==watchVersion)Observe(data,alerts,power);
     }));
    }catch{}finally{Interlocked.Exchange(ref reading,0);}
  });
 }
 void Observe(LinkAccess.Sample data,bool alerts,bool power){
   if(power){
    if(data.battery>=0&&data.battery<=100){
      battery=data.battery;batteryAt=DateTime.UtcNow;
      if(battery>20)lowNotified=false;
    }else battery=-1;
    if(alerts&&lowPower&&battery>=0&&battery<=15&&!lowNotified&&SecondsSince(lowAt)>900){
     lowNotified=true;lowAt=DateTime.UtcNow;LinkAlert("Tablet battery at "+battery+"%.",false);
    }
   }
   if(data.visible)linkInfo="Phone Link window detected. Check pairing in Phone Link.";
   else linkInfo="No Phone Link window detected. Open it to check pairing.";
   if(alerts&&watchLink){
     if(data.call&&!hadCall&&SecondsSince(callAt)>16){
       callAt=DateTime.UtcNow;Incoming(false);
     }else if(data.missed&&!hadMissed&&SecondsSince(missAt)>20){
       missAt=DateTime.UtcNow;LinkAlert("Missed call on your linked device.",sayCalls);
     }else if(waAlerts&&data.whatsapp&&!hadWhatsapp&&!data.call&&!data.missed&&SecondsSince(whatsAt)>15){
       whatsAt=DateTime.UtcNow;LinkAlert("New WhatsApp notification.",false);
     }
     hadCall=data.call;hadMissed=data.missed;hadWhatsapp=data.whatsapp;
   }
   GalaxyStatus();
 }
 static double SecondsSince(DateTime date){return (DateTime.UtcNow-date).TotalSeconds;}
 void GalaxyStatus(){
   if(pane!=TabTitle||connectionLabel==null)return;
   connectionLabel.Text=(battery>=0&&SecondsSince(batteryAt)<90?("Battery "+battery+"%   ·   "):"")+linkInfo;
   signalLabel.Text=lastEvent!=""?lastEvent:watchLink?"Call alerts on   ·   Waiting for a supported call banner":"Call alerts off   ·   Enable in Tablet alerts";
 }
 void LinkAlert(string text,bool speakLocal){
   lastEvent=DateTime.Now.ToString("h:mm tt")+"   ·   "+text;
   GalaxyStatus();
   if(checking)return;
   Balloon("JARVIS  ·  Phone Link",text);
   if(!inTray&&pane=="")Notify(text);
   if(speakLocal)Task.Run(()=>{
     try{using(var speaker=new SpeechSynthesizer()){speaker.SetOutputToDefaultAudioDevice();speaker.Speak(text);}}
     catch{try{System.Media.SystemSounds.Asterisk.Play();}catch{}}
   });
 }
 void Incoming(bool demo){
   int n=++callTicket;callFlash=true;callRing.Visibility=Visibility.Visible;
   UpdateOverlay();UpdateTray();
   LinkAlert(demo?"Test call. Your linked device is ringing.":"Incoming call on your linked device.",sayCalls);
   if(!demo&&!checking&&pauseForCall&&ready)Post("music","","call_pause");
   Later(demo?3600:8500,()=>{if(n!=callTicket||closing)return;callFlash=false;callRing.Visibility=Visibility.Collapsed;UpdateOverlay();UpdateTray();});
 }
 void RouteDevice(string action){
  if(action=="mobile"||action=="dashboard"){Restore();ShowPane(MobileTitle);return;}
  if(action=="alarms"){Restore();ShowPane(action=="alarms"?AlarmTitle:TabTitle);return;}
  if(action=="find"){OpenFind();return;}
  if(action=="battery"){Restore();ShowPane(TabTitle);}
  OpenLink(action);
 }
 void OpenFind(){
  if(checking)return;
  try{Process.Start(new ProcessStartInfo("https://samsungfind.samsung.com/"){UseShellExecute=true});}
  catch{Notify("Open samsungfind.samsung.com to locate or ring the tablet.");}
 }
 void OpenLink(string action){
   if(checking)return;
   int n=++navTicket;
   try{
    Process.Start(new ProcessStartInfo("explorer.exe",@"shell:AppsFolder\Microsoft.YourPhone_8wekyb3d8bbwe!App"){UseShellExecute=true});
   }catch{linkInfo="Open Phone Link from the Windows Start menu.";GalaxyStatus();Notify(linkInfo);return;}
   linkInfo="Opening Phone Link…";GalaxyStatus();
   Task.Run(()=>{
    bool ok=false;
    try{ok=LinkAccess.Navigate(action,()=>n!=Volatile.Read(ref navTicket));}catch{}
    Dispatcher.BeginInvoke(new Action(()=>{
     if(n!=navTicket||closing)return;
     linkInfo=ok?"Confirm the selected device in Phone Link.":Fallback(action);
     GalaxyStatus();
     if(!ok){if(pane=="")Notify(linkInfo);else Balloon("Phone Link",linkInfo);}
     Later(1350,()=>ReadLink(false,true));
    }));
   });
 }
 static string Fallback(string action){
  if(action=="clock")return "In Phone Link, open Apps → Clock or mirror the tablet and open Clock. Save alarms there.";
  if(action=="screen")return "In Phone Link, open Apps → Open phone screen.";
  if(action=="whatsapp")return "In Phone Link, open Apps → WhatsApp.";
  if(action=="calls")return "Select Calls if available, or check calls on the tablet.";
  return "Open Phone Link, check pairing and select the requested tab.";
 }
 void Tile(Grid row,int col,string glyph,string title,string tag,Action click){
   var content=new StackPanel{Width=208,VerticalAlignment=VerticalAlignment.Center};
   var head=new StackPanel{Orientation=Orientation.Horizontal};
   var icon=PrefText(glyph,17,"#91DFFF");icon.FontFamily=new FontFamily("Segoe MDL2 Assets");icon.Margin=new Thickness(0,0,10,0);head.Children.Add(icon);
   head.Children.Add(PrefText(title,15,"#EFF6FF",true));
   content.Children.Add(head);
   var sub=PrefText(tag,12,"#B8C9E5");sub.Margin=new Thickness(0,5,0,0);content.Children.Add(sub);
   var b=new Button{Content=content,Height=69,Background=ColorOf("#1B2D4C"),Margin=new Thickness(3,4,3,4),Padding=new Thickness(9,5,9,5)};
   b.Click+=(s,e)=>click();AutomationProperties.SetName(b,title);
   Grid.SetColumn(b,col);row.Children.Add(b);
 }
 void PairTiles(string glyph1,string a,string sub1,Action first,string glyph2,string b,string sub2,Action second){
   var grid=new Grid();grid.ColumnDefinitions.Add(new ColumnDefinition());grid.ColumnDefinitions.Add(new ColumnDefinition());
   Tile(grid,0,glyph1,a,sub1,first);Tile(grid,1,glyph2,b,sub2,second);Options.Children.Add(grid);
 }
 void TabDashboard(){
   connectionLabel=PrefText("",13,"#9FDBFF");connectionLabel.Margin=new Thickness(4,0,4,7);Options.Children.Add(connectionLabel);
   PairTiles("\uE70A","Phone Link","Pair or view your device",()=>OpenLink("link"),
             "\uE916","Samsung Clock","Manage alarms on the tablet",()=>OpenLink("clock"));
   PairTiles("\uE717","Calls","If supported on your Tab",()=>OpenLink("calls"),
             "\uEA8F","Notifications","View in Phone Link",()=>OpenLink("notifications"));
   PairTiles("\uE8BD","Mirror screen","Control tablet apps",()=>OpenLink("screen"),
             "\uE8F2","Messages","View texts on the PC",()=>OpenLink("messages"));
   PairTiles("\uE8F8","WhatsApp","Open the linked app",()=>OpenLink("whatsapp"),
             "\uE81D","Samsung Find","Locate or ring the tablet",OpenFind);
   signalLabel=PrefText("",13,"#AECCF0");signalLabel.Margin=new Thickness(4,10,2,2);Options.Children.Add(signalLabel);GalaxyStatus();
   ActionBtn("Pairing guide",()=>ShowPane("Link setup"));ActionBtn("Tablet alerts",()=>ShowPane("Tablet alerts"));
   ActionBtn("Laptop alarms",()=>ShowPane(AlarmTitle));
   ReadLink(false,true);
 }
 void SetupLink(){
  PrefTitle("1    Pair your tablet");
  Caption("Connect both devices to the same Wi-Fi. Open Phone Link on Windows and select Android. On the Tab, open Settings → Connected devices → Link to Windows or search Settings for it. Scan the PC code and approve pairing.");
  PrefTitle("2    Enable the features you want");
  Caption("Grant notification access on the Tab for mirrored alerts. Use Bluetooth for calls if Calls is available. A Wi-Fi tablet needs a call source, such as a linked Galaxy phone or a calling app.");
  PrefTitle("3    Manage tablet alarms");
  Caption("In Phone Link, select Apps → Clock. If Apps is unavailable, open the tablet screen and then Clock. Set the alarm and check the time, days, volume and enabled switch on the Tab. Jarvis never silently copies an alarm between devices.");
  PrefTitle("4    Test the connection");
  Caption("Keep Phone Link running. Enable Tablet alerts, test a real call and check the result. Windows may hide notifications in Do not disturb.");
  ActionBtn("Back",()=>ShowPane(TabTitle));ActionBtn("Open Phone Link",()=>OpenLink("link"));ActionBtn("Tablet alerts",()=>ShowPane("Tablet alerts"));
 }
 void AlertPrefs(){
   PrefTitle("Private alerts on this laptop");
   Caption("When enabled, Jarvis checks visible Phone Link controls and Windows Phone Link banners every few seconds. Some versions hide these details. Your selected Phone Link device is the source.");
   Switch("Watch Phone Link for call alerts",watchLink,v=>{watchLink=v;ConfigureWatcher();});
   Switch("Speak incoming and missed call alerts",sayCalls,v=>sayCalls=v);
   Switch("Pause Apple Music on an incoming call",pauseForCall,v=>pauseForCall=v);
   Switch("Show generic WhatsApp alerts",waAlerts,v=>waAlerts=v);
   Switch("Warn at 15% battery when available",lowPower,v=>lowPower=v);
   Caption("Names, codes and message bodies are never announced. Alerts use local Windows speech. Test alert simulates a call without pausing music.");
   ActionBtn("Back",()=>ShowPane(TabTitle));ActionBtn("Test alert",()=>{ShowPane(TabTitle);Incoming(true);});ActionBtn("Open Phone Link",()=>OpenLink("link"));
 }
}

