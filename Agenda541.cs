using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using System.Globalization;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 List<Dict> calendar541=new List<Dict>();
 string calendarStatus="Local scheduler   /   No calendar imported";
 static List<Dict> ParseCalendar541(string text){
  var list=new List<Dict>();
  foreach(var block in Regex.Replace(text,"\\r?\\n[ \\t]","").Split(new[]{"BEGIN:VEVENT"},StringSplitOptions.None).Skip(1)){
   int end=block.IndexOf("END:VEVENT",StringComparison.Ordinal);if(end<0)continue;
   var lines=block.Substring(0,end).Replace("\r","").Split('\n');
   if(lines.Any(x=>x.StartsWith("RRULE:")||x=="STATUS:CANCELLED"||x.StartsWith("CLASS:PRIVATE")||x.StartsWith("CLASS:CONFIDENTIAL")))continue;
   var date=lines.FirstOrDefault(x=>x.StartsWith("DTSTART:")||x.StartsWith("DTSTART;"));
   var title=lines.FirstOrDefault(x=>x.StartsWith("SUMMARY:"));
   if(date==null||title==null||date.Contains("TZID="))continue;
   var raw=date.Substring(date.IndexOf(':')+1);DateTime start;
   if(!DateTime.TryParseExact(raw,new[]{"yyyyMMdd","yyyyMMdd'T'HHmmss","yyyyMMdd'T'HHmmss'Z'"},CultureInfo.InvariantCulture,raw.EndsWith("Z")?DateTimeStyles.AssumeUniversal|DateTimeStyles.AdjustToUniversal:DateTimeStyles.None,out start))continue;
   if(start.Kind==DateTimeKind.Utc)start=start.ToLocalTime();
   var label=title.Substring(8).Replace("\\,",",");if(label.Length>140)label=label.Substring(0,140);
   list.Add(new Dict{{"label",label},{"clock",raw.Length==8?"All day":start.ToString("HH:mm")},{"stamp",start.ToString("yyyy-MM-dd HH:mm")},{"when",start.ToString("ddd dd MMM HH:mm")}});
   if(list.Count>=1000)break;
  }
  return list;
 }
 async void ReadCalendar541(string file){
  try{
   var result=await Task.Run(()=>{
    if(new FileInfo(file).Length>2000000)throw new IOException();
    return ParseCalendar541(File.ReadAllText(file));
   });
   calendar541=result;calendarStatus=result.Count+" imported local events";
  }catch{calendar541.Clear();calendarStatus="Calendar unavailable";}
  if(page541=="brief"&&full54)Brief541(evening541);
  if(page541=="calendar"&&full54)Calendar541();
 }
 void Calendar541(){
  var p=Sheet54("Local calendar");page541="calendar";
  Label54(p,calendarStatus,18,Ice);
  Label54(p,"Link a local .ics file. The dashboard reads public, single events in local time or UTC and all-day events. Recurring, private and named-time-zone events are skipped. No calendar is uploaded.");
  Btn54(p,"Choose .ics file",()=>{
   var open=new Microsoft.Win32.OpenFileDialog{Filter="iCalendar (*.ics)|*.ics",CheckFileExists=true};
   if(open.ShowDialog(centre)==true){
    var file=open.FileName;
    if(new Uri(file).IsUnc)return;
    journal.calendarFile=file;Save54();ReadCalendar541(file);
   }
  });
  if(!String.IsNullOrEmpty(journal.calendarFile)){
   Btn54(p,"Reload",()=>ReadCalendar541(journal.calendarFile));
   Btn54(p,"Unlink calendar",()=>{journal.calendarFile="";calendar541.Clear();calendarStatus="Local scheduler   /   No calendar imported";Save54();Calendar541();});
  }
  Label54(p,"Upcoming",16,Ice);
  foreach(var item in Upcoming541().Take(24))Label54(p,Val(item,"when")+"   /   "+Val(item,"label"));
 }
 IEnumerable<Dict> Upcoming541(){
  string key=DateTime.Now.ToString("yyyy-MM-dd HH:mm");
  return alarmRows.Concat(calendar541).Where(x=>String.CompareOrdinal(Val(x,"stamp"),Val(x,"clock")=="All day"?key.Substring(0,10):key)>=0).OrderBy(x=>Val(x,"stamp"));
 }
}

