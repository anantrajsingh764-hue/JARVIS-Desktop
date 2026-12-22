using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Automation;
using FilePath=System.IO.Path;

partial class JarvisOrb {
 // Retain the previous Startup shortcut name and description during a v2 upgrade.
 const string LinkName="JARVIS FUSION 6.5.1.lnk",LinkMark="JARVIS FUSION 6.5.1 - Start in system tray",LinkTag="Open JARVIS FUSION 6.5.1";
 static readonly string[] LegacyDesktop={"JARVIS Orb 5.0.lnk","JARVIS Orb 5.1.lnk","JARVIS Orb 5.2.lnk","JARVIS Orb 5.2.1.lnk","JARVIS Stark 5.2.2.lnk","JARVIS Stark 5.2.3.lnk","JARVIS Stark 5.2.4.lnk","JARVIS Stark 5.2.4.1.lnk","JARVIS Stark 5.2.5.lnk","JARVIS 5.4.1 Stark.lnk"};
 void MigrateLink(){
  try{
   if(acceptedStartup&&LinkState(true,false)==2){
    var path=LinkFile(true);
    object ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell",true));
    var sh=Com(ws,"CreateShortcut",BindingFlags.InvokeMethod,path);
    string old=(string)Com(sh,"TargetPath",BindingFlags.GetProperty);
    Marshal.ReleaseComObject(sh);Marshal.ReleaseComObject(ws);
    if(String.Equals(FilePath.GetFileName(old),"Jarvis-Stark-5.2.5.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Stark-5.2.4.1.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Stark-5.2.4.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Stark-5.2.3.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Stark-5.2.2.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-5.2.1.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-5.2.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-5.1.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-5.0.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.7.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.6.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.5.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.4.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.3.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.2.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.1.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-4.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-3.exe",StringComparison.OrdinalIgnoreCase)||String.Equals(FilePath.GetFileName(old),"Jarvis-Orb-2.exe",StringComparison.OrdinalIgnoreCase))SetStartup(true);
   }
   // Desktop links are opt-in. Keep earlier versions intact.
  }catch{settingIssue="Check the Windows startup shortcut before your next sign-in.";}
 }
 // Move a previous release's desktop shortcut onto this build and its new name.
 void MigrateDesktop(){
  string desk=Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
  if(String.IsNullOrEmpty(desk))return;
  string current=FilePath.Combine(desk,LinkName);
  foreach(string legacy in LegacyDesktop){
   if(String.Equals(legacy,LinkName,StringComparison.OrdinalIgnoreCase))continue;
   string old=FilePath.Combine(desk,legacy);
   if(!File.Exists(old)||File.Exists(current))continue;
   object ws=null,lnk=null;
   try{
    ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell",true));
    lnk=Com(ws,"CreateShortcut",BindingFlags.InvokeMethod,old);
    string target=(string)Com(lnk,"TargetPath",BindingFlags.GetProperty)??"";Marshal.ReleaseComObject(lnk);lnk=null;
    if(!FilePath.GetFileName(target).StartsWith("Jarvis-Orb-",StringComparison.OrdinalIgnoreCase))continue;
    lnk=Com(ws,"CreateShortcut",BindingFlags.InvokeMethod,current);
    Com(lnk,"TargetPath",BindingFlags.SetProperty,exe);
    Com(lnk,"Arguments",BindingFlags.SetProperty,"");
    Com(lnk,"WorkingDirectory",BindingFlags.SetProperty,FilePath.GetDirectoryName(exe));
    Com(lnk,"Description",BindingFlags.SetProperty,LinkTag);
    Com(lnk,"Save",BindingFlags.InvokeMethod);
    Marshal.ReleaseComObject(lnk);lnk=null;
    File.Delete(old);
   }catch{}finally{
    if(lnk!=null&&Marshal.IsComObject(lnk))Marshal.ReleaseComObject(lnk);
    if(ws!=null&&Marshal.IsComObject(ws))Marshal.ReleaseComObject(ws);
   }
   if(File.Exists(current))break;
  }
 }
 // Older releases wrote their own desktop description; accept it so an upgrade
 // retargets the shortcut rather than reporting a conflict.
 static bool LegacyDesktopTag(string desc){
  return desc=="Open JARVIS Orb 5.2.1"||desc=="Open JARVIS Orb 5.2"||desc=="Open JARVIS Orb 5.1"||desc=="Open JARVIS Orb 5.0"||desc=="Open JARVIS Orb 4.7"||
         desc=="Open JARVIS Orb 4.6"||desc=="Open JARVIS Orb 4.5"||desc=="Open JARVIS Orb 4.4"||
         desc=="Open JARVIS Orb 4.3"||desc=="Open JARVIS Orb 4.2"||desc=="Open JARVIS Orb 4.1"||
         desc=="Open JARVIS Orb 4"||desc=="Open JARVIS Orb 3"||desc=="Open JARVIS Orb 2";
 }
 string LinkFile(bool startup){
  string folder=checking?FilePath.Combine(root,startup?"Test Startup":"Test Desktop"):
    Environment.GetFolderPath(startup?Environment.SpecialFolder.Startup:Environment.SpecialFolder.DesktopDirectory);
  if(String.IsNullOrEmpty(folder))throw new DirectoryNotFoundException();
  if(checking)Directory.CreateDirectory(folder);
  return FilePath.Combine(folder,LinkName);
 }
 static object Com(object obj,string field,BindingFlags flags,params object[] args){
  return obj.GetType().InvokeMember(field,flags,null,obj,args);
 }
 // Match the shortcut name, description and arguments before changing an existing file.
 int LinkState(bool startup,bool create){
  string path=LinkFile(startup);
  bool exists=File.Exists(path);
  if(!exists&&!create)return 0;
  object ws=null,lnk=null;
  try{
   ws=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell",true));
   lnk=Com(ws,"CreateShortcut",BindingFlags.InvokeMethod,path);
    string tag=startup?LinkMark:LinkTag;
    string args=startup?"--tray":"";
    if(exists){
     string desc=(string)Com(lnk,"Description",BindingFlags.GetProperty);
     string target=(string)Com(lnk,"TargetPath",BindingFlags.GetProperty);
     string arg=(string)Com(lnk,"Arguments",BindingFlags.GetProperty);
     if(arg!=args)return -1;
     if(desc!=tag&&!( !startup && LegacyDesktopTag(desc)))return -1;
    if(String.Equals(exe,target,StringComparison.OrdinalIgnoreCase))return 1;
    if(!create)return 2;
   }
   if(create){
    Com(lnk,"TargetPath",BindingFlags.SetProperty,exe);
    Com(lnk,"Arguments",BindingFlags.SetProperty,args);
    Com(lnk,"WorkingDirectory",BindingFlags.SetProperty,FilePath.GetDirectoryName(exe));
    Com(lnk,"Description",BindingFlags.SetProperty,tag);
    Com(lnk,"Save",BindingFlags.InvokeMethod);
   }
  }finally{
   if(lnk!=null&&Marshal.IsComObject(lnk))Marshal.ReleaseComObject(lnk);
   if(ws!=null&&Marshal.IsComObject(ws))Marshal.ReleaseComObject(ws);
  }
  return LinkState(startup,false);
 }
 string settingIssue="";
 bool SetStartup(bool enable){
  try{
    int prior=LinkState(true,false);
    if(prior<0){settingIssue="A different shortcut uses the same name in Startup. It was left untouched.";return false;}
    if(enable){
     if(LinkState(true,true)!=1)throw new IOException();
    }else if(prior==1||prior==2){
     File.Delete(LinkFile(true));
     if(File.Exists(LinkFile(true)))throw new IOException();
    }
    acceptedStartup=true;Save();settingIssue="";return true;
  }catch{settingIssue="Windows could not change the Startup shortcut. Check your Startup folder permissions.";return false;}
 }
 void FirstStartup(){
   // The versioned installer owns first-time migration; respect manual removal.
   if(!checking && LinkState(true,false)==1)acceptedStartup=true;
 }
 void DesktopLink(){
  try{
   if(LinkState(false,true)!=1)throw new IOException();
    Dismiss();Notify("JARVIS FUSION 6.5.1 is on your desktop.");
  }catch{MessageBox.Show("Couldn’t create the shortcut. Check for a different shortcut with the same name.","JARVIS Orb");}
 }
 TextBlock PrefText(string text,double font,string color,bool bold=false){
  return new TextBlock{Text=text,FontSize=font,Foreground=ColorOf(color),FontWeight=bold?FontWeights.SemiBold:FontWeights.Normal,VerticalAlignment=VerticalAlignment.Center,TextWrapping=TextWrapping.Wrap};
 }
 StackPanel Options{get{return Get<StackPanel>("Contents");}}
 void PrefTitle(string label){
  var t=PrefText(label,13,"#9ACFFB",true);
  t.Margin=new Thickness(2,4,0,8);Options.Children.Add(t);
 }
 void Caption(string text,bool warn=false){
  var t=PrefText(text,12.5,warn?"#FFBF92":"#AEBFDD");t.Margin=new Thickness(2,6,3,8);Options.Children.Add(t);
 }
 void OptionsRow(string[] labels,int selected,Action<int> pick){
  var row=new Grid();
  for(int i=0;i<labels.Length;i++){
   int n=i;row.ColumnDefinitions.Add(new ColumnDefinition());
   var b=new Button{Content=labels[i],Margin=new Thickness(3,2,3,2),Padding=new Thickness(8,8,8,8),FontSize=13,
     FontWeight=i==selected?FontWeights.SemiBold:FontWeights.Normal,
     Background=ColorOf(i==selected?"#94DCFF":"#1C2B45"),Foreground=ColorOf(i==selected?"#09203B":"#DAE6FF")};
   AutomationProperties.SetName(b,labels[i]+(i==selected?" selected":""));Grid.SetColumn(b,i);
   b.Click+=(s,e)=>{pick(n);Save();ShowPane("Settings");};row.Children.Add(b);
  }
  Options.Children.Add(row);
 }
 void Switch(string label,bool on,Action<bool> apply,string help=""){
  var row=new Grid{Width=455};
  var text=PrefText(label,14.5,"#E9F0FE");text.HorizontalAlignment=HorizontalAlignment.Left;row.Children.Add(text);
  var dot=new Ellipse{Width=15,Height=15,HorizontalAlignment=on?HorizontalAlignment.Right:HorizontalAlignment.Left,
      VerticalAlignment=VerticalAlignment.Center,Margin=new Thickness(3),Fill=ColorOf(on?"#0E2944":"#E8EEFF")};
  var toggle=new Border{Background=ColorOf(on?"#83DAFF":"#415574"),Width=39,Height=21,CornerRadius=new CornerRadius(12),Child=dot,HorizontalAlignment=HorizontalAlignment.Right};
  row.Children.Add(toggle);
  var b=new Button{Content=row,Padding=new Thickness(5,6,5,6),Height=39,Margin=new Thickness(1),HorizontalAlignment=HorizontalAlignment.Stretch};
  if(help!="")b.ToolTip=help;
  AutomationProperties.SetName(b,label+(on?" on":" off"));
  b.Click+=(s,e)=>{apply(!on);Save();Update();ShowPane("Settings");};
  Options.Children.Add(b);
 }
 void Preferences(){
  PrefTitle("Interface display mode (F11)");
  OptionsRow(new[]{"Stark HUD","Orb Mode"},displayMode=="orb"?1:0,
      i=>SwitchDisplayMode(i==0?"stark":"orb"));
  PrefTitle("Orb in the background");
  OptionsRow(new[]{"On wake","Always visible","Hidden"},mode=="never"?2:mode=="always"?1:0,
      i=>BackgroundMode(i==0?"wake":i==1?"always":"never",false));
  Caption(mode=="wake"?"Say “Hey Jarvis” or use push-to-talk. The orb hides after follow-up.":
    mode=="never"?"Jarvis stays in the tray. Microphone and audio settings are unchanged.":"The orb floats above other windows. Drag it to move it.");
  PrefTitle("Floating orb size");
  OptionsRow(new[]{"Small","Medium","Large"},orbSize==104?0:orbSize==180?2:1,
     i=>{orbSize=i==0?104:i==1?138:180;MoveOverlay();});
  Options.Children.Add(new Border{Height=1,Background=ColorOf("#2B3E5A"),Margin=new Thickness(4,14,4,7)});
  int startup;
  try{startup=LinkState(true,false);}catch{startup=-1;}
  Switch("Start in the tray at Windows sign-in",startup==1,b=>SetStartup(b),"Uses a shortcut in your Windows Startup folder.");
  if(settingIssue!="")Caption(settingIssue,true);
  else if(startup==2)Caption("Turn this on to point the startup shortcut at this copy.",true);
  else if(startup<0)Caption("Could not verify the Windows Startup shortcut.",true);
  Switch("Close to tray",closeToTray,b=>closeToTray=b,"When disabled, closing the main window quits Jarvis.");
  Switch("Reduce motion",quiet,b=>quiet=b);
  Caption("Click the tray icon to reopen Jarvis. Right-click it for mic controls or Quit.");
  ActionBtn("OmniGPT",()=>ShowPane("OmniGPT"));
  ActionBtn("Engine",()=>ShowPane("Engine"));
  ActionBtn("Hide in tray",Park).IsEnabled=HasTray;
  ActionBtn("Quit Jarvis",Quit);
 }
}



