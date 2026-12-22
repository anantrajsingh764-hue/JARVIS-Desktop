using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Automation;
using System.Text.RegularExpressions;
using Dict=System.Collections.Generic.Dictionary<string,object>;

partial class JarvisOrb {
 readonly List<Dict> alarmRows=new List<Dict>();
 Dict selectedAlarm;
 string scheduleError="";
 int alarmTotal;
 string chosenRepeat;
 TextBox timeInput,labelInput;
 void ScheduleData(Dict d){
   alarmRows.Clear();
   var rows=d["rows"] as System.Collections.IEnumerable;
   if(rows!=null)foreach(object item in rows)if(item is Dict)alarmRows.Add((Dict)item);
   alarmTotal=Convert.ToInt32(d["total"]);
   if(True(d,"saved")){
    scheduleError="";
    if(pane=="Laptop alarm"||pane=="Remove alarm"){ShowPane(AlarmTitle);return;}
   }
   if(pane==AlarmTitle)ShowPane(AlarmTitle);
 }
 void SendSchedule(string action,int minutes=0){
   if(!ready){scheduleError="Start Mark II before changing a laptop schedule.";ShowPane(AlarmTitle);return;}
   string key="",stamp="",clock="",label="";
   if(action=="remove"||action=="save"){
     if(selectedAlarm!=null){key=Val(selectedAlarm,"id");stamp=Val(selectedAlarm,"stamp");}
     if(action=="save"){clock=timeInput.Text.Trim();label=labelInput.Text.Trim();}
   }
   scheduleError="";
   try{Write(js.Serialize(new{kind="schedule",action,minutes,key,stamp,clock,label,repeat=chosenRepeat}));}
   catch{Error("Connection closed","Click the orb to restart Jarvis.");}
 }
 Button Compact(string label,Action action){
   var b=new Button{Content=label,Background=ColorOf("#223858"),FontSize=12.5,Padding=new Thickness(10,5,10,5),Margin=new Thickness(3),MinHeight=30};
   b.Click+=(s,e)=>action();return b;
 }
 void AlarmList(){
  Get<TextBlock>("Title").Text="Laptop alarms and timers";
  if(scheduleError!="")Caption(scheduleError,true);
  if(!ready)Caption("Waiting for Mark II. Samsung Clock can still be opened separately.",true);
  if(ready&&ring){
   PrefTitle("Ringing now");
   var active=new StackPanel{Orientation=Orientation.Horizontal};
   active.Children.Add(Compact("Snooze 9 min",()=>SendSchedule("snooze")));
   active.Children.Add(Compact("Stop",()=>Post("silence")));Options.Children.Add(active);
  }
  PrefTitle("Quick timer");
  var row=new StackPanel{Orientation=Orientation.Horizontal};
  foreach(int n in new[]{5,10,25,45,60}){
   int minutes=n;
   var b=Compact(n+" min",()=>SendSchedule("timer",minutes));b.Width=85;b.IsEnabled=ready;row.Children.Add(b);
  }
  Options.Children.Add(row);
  Caption("These ring on the laptop while Jarvis is running and Windows is awake. Choose Jarvis Mobile for tablet alarms.");
  PrefTitle("Upcoming   ·   "+alarmTotal);
  if(alarmRows.Count==0&&ready)Caption("No laptop alarms, timers or reminders are scheduled.");
  foreach(Dict d in alarmRows){
   var data=d;
   var card=new DockPanel{Margin=new Thickness(3,3,3,5)};
   var tools=new StackPanel{Orientation=Orientation.Horizontal,VerticalAlignment=VerticalAlignment.Center};
   string kind=Val(data,"kind"),label=Val(data,"label"),repeat=Val(data,"repeat");
   if(kind=="alarm"&&(repeat=="once"||repeat=="daily"||repeat=="weekdays"))
      tools.Children.Add(Compact("Edit",()=>{selectedAlarm=data;ShowPane("Laptop alarm");}));
   tools.Children.Add(Compact("Remove",()=>{selectedAlarm=data;ShowPane("Remove alarm");}));
   DockPanel.SetDock(tools,Dock.Right);card.Children.Add(tools);
   var body=new StackPanel{VerticalAlignment=VerticalAlignment.Center};
   body.Children.Add(PrefText((label!=""?label:char.ToUpperInvariant(kind[0])+kind.Substring(1)),15,"#EAF3FF",true));
   body.Children.Add(PrefText(Val(data,"when")+"   ·   "+(repeat=="once"?kind:repeat),12.5,"#A6C7F6"));
   card.Children.Add(body);
   Options.Children.Add(new Border{Child=card,Padding=new Thickness(12,6,8,6),Margin=new Thickness(2,3,2,3),CornerRadius=new CornerRadius(14),Background=ColorOf("#182942")});
  }
  if(alarmTotal>alarmRows.Count)Caption("Showing the next "+alarmRows.Count+" items.");
  ActionBtn("New alarm",()=>{selectedAlarm=null;ShowPane("Laptop alarm");}).IsEnabled=ready;
  ActionBtn("Refresh",()=>SendSchedule("list")).IsEnabled=ready;
  ActionBtn("Jarvis Mobile",()=>ShowPane(MobileTitle));
 }
 TextBox EditField(string value,string title,int length){
  var box=new TextBox{Text=value,FontSize=17,Foreground=Brushes.White,Background=ColorOf("#1D304D"),BorderThickness=new Thickness(1),
    BorderBrush=ColorOf("#395675"),Padding=new Thickness(12,7,12,7),CaretBrush=Brushes.White,MaxLength=length,Margin=new Thickness(3,0,3,9)};
  AutomationProperties.SetName(box,title);Options.Children.Add(box);return box;
 }
 void AlarmForm(){
  bool edit=selectedAlarm!=null;
  L("Title").Text=edit?"Edit laptop alarm":"New laptop alarm";
  PrefTitle("Time   ·   24-hour clock");
  timeInput=EditField(edit?Val(selectedAlarm,"clock"):"07:00","Alarm time",5);
  PrefTitle("Label");
  labelInput=EditField(edit?Val(selectedAlarm,"label"):"","Alarm label",64);
  PrefTitle("Repeat");
  chosenRepeat=edit?Val(selectedAlarm,"repeat"):"once";
  var options=new StackPanel{Orientation=Orientation.Horizontal};
  string[] keys={"once","daily","weekdays"};
  Action redraw=()=>{foreach(Button button in options.Children){
     bool ch=(string)button.Tag==chosenRepeat;
     button.Background=ColorOf(ch?"#94DCFF":"#223858");button.Foreground=ColorOf(ch?"#09203B":"#DAE6FF");
  }};
  foreach(string k in keys){
   string item=k;var b=Compact(k=="once"?"Once":k=="daily"?"Daily":"Mon – Fri",()=>{chosenRepeat=item;redraw();});b.Width=144;b.Tag=k;options.Children.Add(b);
  }
  Options.Children.Add(options);redraw();
  Caption("Uses the next matching time in Windows local time. Check the saved date below the alarm label.");
  var err=PrefText("",13,"#FFB893");Options.Children.Add(err);
  ActionBtn("Cancel",()=>ShowPane(AlarmTitle));
  var save=ActionBtn("Save on laptop",()=>{});
  save.Click+=(s,e)=>{
   if(!Regex.IsMatch(timeInput.Text.Trim(),@"^(?:[01]?\d|2[0-3]):[0-5]\d$")){err.Text="Enter a time such as 06:30 or 18:45.";return;}
   save.IsEnabled=false;SendSchedule("save");Later(6000,()=>save.IsEnabled=true);
  };
  timeInput.Focus();timeInput.SelectAll();
 }
 void ConfirmAlarm(){
   if(selectedAlarm==null){ShowPane(AlarmTitle);return;}
   L("Title").Text="Remove this laptop item?";
   Line(Val(selectedAlarm,"label")==""?Val(selectedAlarm,"kind"):Val(selectedAlarm,"label"),true);
   Caption(Val(selectedAlarm,"when")+"   ·   "+Val(selectedAlarm,"repeat"));
   Caption("This removes the selected item and all its future repeats from Mark II. Tablet alarms are unchanged.");
   ActionBtn("Keep",()=>ShowPane(AlarmTitle));
   ActionBtn("Remove",()=>SendSchedule("remove"));
 }
}

