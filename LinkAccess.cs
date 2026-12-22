using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
using System.Text.RegularExpressions;
using A=System.Windows.Automation;
using System.Linq;

// Limit interactions to the visible Phone Link UI and the system's Phone Link toast.
internal static class LinkAccess {
 internal class Sample {
   internal bool visible,call,missed,whatsapp;
   internal int battery=-1;
 }
 delegate bool ForWindow(IntPtr hwnd,IntPtr data);
 [DllImport("user32.dll")] static extern bool EnumWindows(ForWindow cb,IntPtr data);
 [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
 static readonly string[] hosts={"PhoneExperienceHost","YourPhone","PhoneLink","YourPhoneAppProxy"};
 static List<IntPtr> Windows(bool system){
   var result=new List<IntPtr>();
   EnumWindows(delegate(IntPtr hwnd,IntPtr unused){
     try{
       if(!IsWindowVisible(hwnd))return true;
       int pid;GetWindowThreadProcessId(hwnd,out pid);
       using(var p=Process.GetProcessById(pid)){
         string n=p.ProcessName;
         if(system?n.Equals("ShellExperienceHost",StringComparison.OrdinalIgnoreCase):
             hosts.Contains(n,StringComparer.OrdinalIgnoreCase))result.Add(hwnd);
       }
     }catch{}
     return true;
   },IntPtr.Zero);
   return result;
 }
 static A.Condition Match(A.AutomationProperty prop,params string[] values){
   var set=values.Select(s=>(A.Condition)new A.PropertyCondition(prop,s,A.PropertyConditionFlags.IgnoreCase)).ToArray();
   return set.Length==1?set[0]:new A.OrCondition(set);
 }
 static A.Condition Types(params A.ControlType[] values){
   return new A.OrCondition(values.Select(v=>(A.Condition)new A.PropertyCondition(A.AutomationElement.ControlTypeProperty,v)).ToArray());
 }
 static bool Has(A.AutomationElement root,params string[] text){
   var c=new A.AndCondition(Match(A.AutomationElement.NameProperty,text),new A.PropertyCondition(A.AutomationElement.IsOffscreenProperty,false));
   return root.FindFirst(A.TreeScope.Descendants,c)!=null;
 }
 static bool Select(A.AutomationElement root,params string[] names){
   var c=new A.AndCondition(Match(A.AutomationElement.NameProperty,names),
     Types(A.ControlType.Button,A.ControlType.TabItem,A.ControlType.ListItem,A.ControlType.Hyperlink,A.ControlType.MenuItem,A.ControlType.RadioButton,A.ControlType.DataItem));
   foreach(A.AutomationElement el in root.FindAll(A.TreeScope.Descendants,c)){
    try{
     if(!el.Current.IsEnabled)continue;
     object ctrl;
     if(el.TryGetCurrentPattern(A.InvokePattern.Pattern,out ctrl)){((A.InvokePattern)ctrl).Invoke();return true;}
     if(el.TryGetCurrentPattern(A.SelectionItemPattern.Pattern,out ctrl)){((A.SelectionItemPattern)ctrl).Select();return true;}
    }catch{}
   }
   return false;
 }
 internal static bool Navigate(string what,Func<bool> obsolete){
   if(what=="link"||what=="battery")return true;
   bool app=what=="clock"||what=="whatsapp"||what=="screen";
   string tab=app||what=="apps"?"Apps":what=="notifications"?"Notifications":what=="calls"?"Calls":what=="messages"?"Messages":"";
   if(tab=="")return false;
   bool picked=false;
   for(int attempt=0;attempt<13&&!obsolete();attempt++){
    Thread.Sleep(350);
    foreach(IntPtr hwnd in Windows(false)){
     if(obsolete())return false;
     try{
      var root=A.AutomationElement.FromHandle(hwnd);
      if(!picked&&Select(root,tab)){
        if(!app)return true;
        picked=true;continue;
      }
      if(app&&picked){
        if(what=="clock"&&Select(root,"Clock","Samsung Clock","Clock, app","Open Clock"))return true;
        if(what=="whatsapp"&&Select(root,"WhatsApp","Open WhatsApp"))return true;
        if(what=="screen"&&Select(root,"Open phone screen","Open tablet screen","Phone screen","Open device screen"))return true;
      }
     }catch{}
    }
   }
   return false;
 }
 internal static int Battery(string label){
   if(String.IsNullOrEmpty(label)||label.Length>120||!Regex.IsMatch(label,@"\bbattery\b|\bcharging\b",RegexOptions.IgnoreCase))return -1;
   var m=Regex.Match(label,@"(?<!\d)(100|[1-9]?\d)\s*(?:%|percent\b)",RegexOptions.IgnoreCase);
   return m.Success?Int32.Parse(m.Groups[1].Value):-1;
 }
 static int GetBattery(A.AutomationElement root){
   var list=root.FindAll(A.TreeScope.Descendants,Types(A.ControlType.Image,A.ControlType.ProgressBar,A.ControlType.Button,A.ControlType.Custom));
   int examined=0;
   foreach(A.AutomationElement el in list){
     if(++examined>120)break;
     try{
      string id=el.Current.AutomationId??"";
      string name=el.Current.Name??"";
      int pc=Battery(name);
      if(pc>=0)return pc;
      if(id.IndexOf("battery",StringComparison.OrdinalIgnoreCase)>=0){
       pc=Battery("Battery "+name+" "+el.Current.HelpText);
       if(pc>=0)return pc;
      }
     }catch{}
   }
   return -1;
 }
 internal static bool Ringing(bool phoneLink,bool incoming,bool answer,bool decline){
   return phoneLink&&((answer&&decline)||(incoming&&(answer||decline)));
 }
 static void Inspect(A.AutomationElement root,bool toast,Sample sample){
   if(toast&&!Has(root,"Phone Link","Microsoft Phone Link"))return;
   bool answer=Has(root,"Accept","Accept call","Answer","Answer call","Pick up","Answer incoming call");
   bool decline=Has(root,"Decline","Reject","Decline call","Reject call","Dismiss call","Ignore call");
   if(answer||decline)sample.call|=Ringing(true,Has(root,"Incoming call","Incoming video call","Incoming voice call","Incoming audio call","Incoming WhatsApp call"),answer,decline);
   if(toast){
     sample.missed|=Has(root,"Missed call","Missed voice call","Missed video call");
     sample.whatsapp|=Has(root,"WhatsApp","WhatsApp Messenger","WhatsApp Business");
   }
 }
 internal static Sample Read(bool alerts,bool battery){
   var s=new Sample();
   foreach(IntPtr hwnd in Windows(false)){
    try{
     var root=A.AutomationElement.FromHandle(hwnd);
     s.visible=true;
     if(alerts)Inspect(root,false,s);
     if(battery&&s.battery<0)s.battery=GetBattery(root);
    }catch{}
   }
   if(alerts)foreach(IntPtr hwnd in Windows(true)){
     try{
      var root=A.AutomationElement.FromHandle(hwnd);
      var cards=root.FindAll(A.TreeScope.Descendants,Match(A.AutomationElement.AutomationIdProperty,"ToastView","ToastViewHost","ToastContent"));
      foreach(A.AutomationElement card in cards)Inspect(card,true,s);
     }catch{}
   }
   return s;
 }
}

