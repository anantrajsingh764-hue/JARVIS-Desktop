using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Automation;
using Dict=System.Collections.Generic.Dictionary<string,object>;

partial class JarvisOrb {
 const string MobileTitle="Jarvis Mobile";
 string mobileText="Connect the tablet and laptop to the same trusted Wi-Fi.";
 bool mobileWarn;
 TextBlock mobileStatus;
 StackPanel mobileList;
 void MobileSend(string action,string text="",string ip="",string key="",string stamp=""){
  if(!ready){mobileStatus.Text="Start Mark II first, then reopen the tablet panel.";return;}
  mobileStatus.Text="Checking tablet…";
  try{Write(js.Serialize(new{kind="mobile",action,text,ip,key,stamp}));}
  catch{mobileStatus.Text="Connection closed. Restart the engine.";}
 }
 void MobileResult(Dict data){
  mobileText=Val(data,"text");mobileWarn=!True(data,"ok");
  if(pane!=MobileTitle){Notify(mobileText);return;}
  mobileStatus.Text=mobileText;
  mobileStatus.Foreground=ColorOf(mobileWarn?"#FFBA99":"#78E3D3");
  if(Val(data,"action")=="forget"||mobileWarn)mobileList.Children.Clear();
  if(!mobileWarn&&(Val(data,"action")=="set"||Val(data,"action")=="cancel"||Val(data,"action")=="testalarm")){
    mobileList.Children.Clear();
    mobileList.Children.Add(PrefText("Refresh to see the updated alarm list.",13,"#BDD6FB"));return;
  }
  if(!data.ContainsKey("rows")||data["rows"]==null)return;
  mobileList.Children.Clear();
  foreach(var item in (System.Collections.IEnumerable)data["rows"]){
   string stamp=Convert.ToString(item);
   var line=new DockPanel{Margin=new Thickness(3,2,3,2)};
   var cancel=Compact("Cancel",()=>{
    if(MessageBox.Show(this,"Cancel the tablet alarm for "+stamp+"?","Jarvis Mobile",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes)
      MobileSend("cancel","","","",stamp);
   });
   DockPanel.SetDock(cancel,Dock.Right);line.Children.Add(cancel);
   line.Children.Add(PrefText(stamp,15,"#EAF3FF",true));mobileList.Children.Add(line);
  }
  if(mobileList.Children.Count==0)mobileList.Children.Add(PrefText("No upcoming Jarvis alarms.",13,"#BDD6FB"));
 }
 void MobilePanel(){
  PrefTitle("GALAXY TAB S10 LITE     /     LOCAL WI-FI");
  mobileStatus=PrefText(mobileText,14,mobileWarn?"#FFBA99":"#78E3D3",true);
  mobileStatus.Margin=new Thickness(3,0,3,9);Options.Children.Add(mobileStatus);
  PairTiles("\uE83F","Battery","Read current charge",()=>MobileSend("battery"),
            "\uE767","Ring tablet","Play the alarm sound",()=>MobileSend("ring"));
  PrefTitle("Tablet time   ·   Choose where to set the alarm");
  var field=EditField("","Tablet alarm time",24);
  Options.Children.Remove(field);
  var row=new DockPanel();
  var set=Compact("Jarvis",()=>MobileSend("set",field.Text.Trim()));
  DockPanel.SetDock(set,Dock.Right);row.Children.Add(set);
  var clock=Compact("Samsung Clock",()=>MobileSend("clock",field.Text.Trim()));DockPanel.SetDock(clock,Dock.Right);row.Children.Add(clock);
  var trial=Compact("Test Jarvis",()=>MobileSend("testalarm"));
  DockPanel.SetDock(trial,Dock.Right);row.Children.Add(trial);row.Children.Add(field);Options.Children.Add(row);
  Caption("Voice uses Samsung Clock. Check and cancel there. Test Jarvis rings in two minutes.");
  PrefTitle("Jarvis alarms");
  mobileList=new StackPanel();Options.Children.Add(mobileList);
  mobileList.Children.Add(PrefText("Refresh to check saved alarms on the tablet.",13,"#AEBFDD"));
  ActionBtn("Pair tablet",()=>ShowPane("Pair tablet"));
  ActionBtn("Refresh",()=>MobileSend("list"));
  ActionBtn("Phone Link (optional)",()=>ShowPane(TabTitle));
  if(ready&&!checking)MobileSend("info");
 }
 void PairPanel(){
  PrefTitle("Connect Jarvis Mobile");
  Caption("On the tablet, allow notifications and alarms, then tap Start Wi-Fi link. Use a trusted network. Alarm times travel over local Wi-Fi without encryption.");
  PrefTitle("Tablet IPv4 address");
  var ip=EditField("","Tablet IPv4 address",15);
  PrefTitle("Private code   ·   20 characters");
  var code=new PasswordBox{FontSize=17,Foreground=Brushes.White,Background=ColorOf("#1D304D"),BorderBrush=ColorOf("#395675"),Padding=new Thickness(12,7,12,7),CaretBrush=Brushes.White,MaxLength=20,Margin=new Thickness(3,0,3,9)};
  AutomationProperties.SetName(code,"Tablet pairing code");Options.Children.Add(code);
  Caption("Orb checks the tablet before saving its code under your Windows account. Pair again if its Wi-Fi address changes.");
  mobileStatus=PrefText("",14,"#FFBA99");Options.Children.Add(mobileStatus);
  ActionBtn("Back",()=>ShowPane(MobileTitle));
  ActionBtn("Forget tablet",()=>{ShowPane(MobileTitle);MobileSend("forget");});
  ActionBtn("Pair",()=>{
   if(!ready){mobileStatus.Text="Start Mark II first.";return;}
   string key=code.Password;code.Clear();ShowPane(MobileTitle);MobileSend("pair","",ip.Text,key);
  });
 }
}

