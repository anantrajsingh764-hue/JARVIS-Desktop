using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Linq;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 bool Show61(string t){
  if(!checking&&(t=="compact"||t=="expanded"))return false;
  if(!checking&&t=="tray"){TrayOnly632();return true;}
  if(closing||navHidden||hidden54)return false;
  if(t=="tray"){Stop54();ParkAuroraToTray();return true;}
  if(t=="compact"||t=="expanded"){Leave54(t);return true;}
  Enter54();if(!full54)return false;
  Layout54("Command");
  switch(t){
   case "stark":break;
   case "brief":case "evening":LoadBrief541(false);Brief541(t=="evening");break;
   case "study":StudyPlan541(true);break;
   case "settings":Settings541();break;
   case "palette":Palette61();break;
   default:Cortex60(t,true);break;
  }
  return true;
 }
 bool Visible61(string t){
  if(t=="tray")return inTray&&!full54&&!auroraCompactShown&&!auroraPanelShown;
  if(t=="expanded"||t=="compact"){
   var w=t=="compact"?auroraCompactWin:auroraPanelWin;
   return !full54&&w!=null&&w.IsVisible&&w.WindowState!=WindowState.Minimized;
  }
  if(!full54||!centre.IsVisible||centre.WindowState==WindowState.Minimized||!board.IsVisible)return false;
  if(t=="stark")return !sheet.IsVisible;
  return sheet.IsVisible&&sheet.ActualHeight>0&&(page541=="cortex"?cortexTab60==t:page541==(t=="evening"?"brief":t));
 }
 void Palette61(){
  var p=Sheet54("COMMAND   /   6.2");page541="palette";
  var input=Mount(p,new TextBox{FontSize=19,Padding=Gap(12,10),Background=ColorOf("#101F32"),Foreground=ColorOf(White54),CaretBrush=ColorOf(Ice)});
  var result=Mount(p,new StackPanel());
  string[] items={"Open Cortex Center","Show API usage","Show diagnostics","Show my memories","Open settings","Open Notepad","Open Apple Music","Start a study timer","Show study progress","Daily briefing","Open activity","Open goals","Open privacy","Switch to Aurora","Switch to compact mode","Switch to STARK mode","Pause music","Resume music","Show system status"};
  Action<string> run=x=>{Layout54("Command");query54.Text=x;Send54();};
  Func<string[]> matches=()=>items.Where(x=>x.IndexOf(input.Text.Trim(),StringComparison.OrdinalIgnoreCase)>=0).ToArray();
  Action update=()=>{
   result.Children.Clear();
   foreach(var x in matches())Btn54(result,x,()=>run(x));
   if(input.Text.Trim()!="")Btn54(result,"Find in local memory",()=>{cortexSearch60=input.Text.Trim();Cortex60("memory",true);});
  };
  input.TextChanged+=(s,e)=>update();input.KeyDown+=(s,e)=>{if(e.Key==Key.Enter){e.Handled=true;var x=matches().FirstOrDefault();if(x!=null)run(x);else if(input.Text.Trim()!=""){cortexSearch60=input.Text.Trim();Cortex60("memory",true);}}};
  update();Later(70,()=>{if(page541=="palette")input.Focus();});
 }
}

