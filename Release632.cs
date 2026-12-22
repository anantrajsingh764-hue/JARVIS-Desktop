using System;
using System.IO;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Text.RegularExpressions;
using System.Text;
using System.Threading.Tasks;
using Path=System.IO.Path;
partial class JarvisOrb {
 static readonly string package632=Path.GetDirectoryName(typeof(JarvisOrb).Assembly.Location);
 static readonly string project632=Directory.GetParent(package632).FullName;
 static readonly string profile632=Path.Combine(project632,"jarvis-mark-ii-main");
 static readonly string python632=Path.Combine(profile632,".venv","Scripts","python.exe");
 static void Record632(string code){
  try {
   Directory.CreateDirectory(dir);
   string file=Path.Combine(dir,"fusion632-health.log");
   if(File.Exists(file)&&new FileInfo(file).Length>256000)File.Copy(file,file+".previous",true);
   string line=DateTime.UtcNow.ToString("o")+"  "+code+Environment.NewLine;
   if(File.Exists(file)&&new FileInfo(file).Length>256000)File.WriteAllText(file,line);else File.AppendAllText(file,line);
  } catch(IOException){} catch(UnauthorizedAccessException){}
 }
 static bool Installed632(string folder){
  foreach(string part in new[]{@"backend\jarvis\app.py",@"backend\jarvis\monitor.py",@"backend\jarvis\voice\tts.py",
    @"engine63\brain\brain.py",@"engine63\brain\llm.py",@"engine63\brain\scheduler62.py",@"engine63\fusion\orchestrator.py",
    @"engine63\fusion\verification.py",@"engine63\fusion\calculator.py",@"engine63\fusion\opensky_worker.js",
    @"engine63\cortex\runtime_core.py",@"engine63\tools\system.py"})
   if(!File.Exists(Path.Combine(folder,part)))return false;
  return File.Exists(python632)&&File.Exists(Path.Combine(profile632,"main.py"));
 }
 static bool Earlier632(string name){
  var m=Regex.Match(name,@"^Jarvis-(?:Orb|Stark|Cortex|Fusion)-(\d+(?:\.\d+){1,3})$",RegexOptions.IgnoreCase);
  Version version;
  return m.Success&&Version.TryParse(m.Groups[1].Value,out version)&&version<new Version(6,5,1);
 }
 static bool Retire632(){
  foreach(var p in Process.GetProcesses()){
   using(p)try{
    if(!Earlier632(p.ProcessName)||p.SessionId!=Process.GetCurrentProcess().SessionId)continue;
    string location=p.MainModule.FileName;
    if(!location.StartsWith(project632+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))continue;
    // Request a normal close only. A tray-resident release may require manual exit.
    if(!p.CloseMainWindow()||!p.WaitForExit(4000))return false;
   }catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
  }
  return true;
 }
 static int Check632(){
  if(!Installed632(package632)||Installed632(Path.Combine(package632,"missing"))||
     !Earlier632("Jarvis-Orb-5.3")||!Earlier632("Jarvis-Stark-5.2.4")||!Earlier632("Jarvis-Fusion-6.3.1")||
     Earlier632("Jarvis-Fusion-6.5.1")||Earlier632("python")||Earlier632("node"))return 30;
  bool first,second;
  string name=@"Local\JarvisOrb-2-check632-"+Guid.NewGuid().ToString("N");
  using(var a=new Mutex(true,name,out first))using(var b=new Mutex(false,name,out second)){
   if(!first||second)return 31;
  }
  string folder=Path.Combine(Path.GetTempPath(),"Fusion632-"+Guid.NewGuid().ToString("N"));
  Directory.CreateDirectory(folder);
  try{
   File.WriteAllText(Path.Combine(folder,"orb-check.flag"),"");
   for(int i=0;i<2;i++){
    var info=new ProcessStartInfo(python632,"-B -u -X utf8 -c \"import base64,sys;exec(compile(base64.b64decode(sys.stdin.buffer.readline()),'<orb>','exec'))\" --orb-test --isolated632"){
     WorkingDirectory=folder,UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true};
    info.EnvironmentVariables["ORB_DESKTOP_EXE"]=exe;
    info.EnvironmentVariables["FUSION632_OWNER"]=Process.GetCurrentProcess().Id.ToString();
    using(var p=Process.Start(info)){
     try {
      p.BeginErrorReadLine();
      p.StandardInput.WriteLine(Convert.ToBase64String(Encoding.UTF8.GetBytes(Read("bridge"))));
      p.StandardInput.Flush();
      var task=Task.Run(()=>{
       string line;
       while((line=p.StandardOutput.ReadLine())!=null){
        if(line.Contains("\"type\": \"fatal\""))return false;
        if(line.Contains("\"type\": \"ready\"")){
         p.StandardInput.WriteLine("{\"kind\":\"ping\"}");p.StandardInput.Flush();
        }
        if(line.Contains("\"type\": \"pong\""))return true;
       }
       return false;
      });
      if(!task.Wait(35000)||!task.Result)return 32;
      if(i==0){p.StandardInput.WriteLine("{\"kind\":\"quit\"}");p.StandardInput.Flush();}
      p.StandardInput.Close();
      if(!p.WaitForExit(8000)||p.ExitCode!=0)return 33;
     }finally{if(!p.HasExited)p.Kill();}
    }
   }
   return 0;
  }finally{
   if(Path.GetDirectoryName(Path.GetFullPath(folder)).TrimEnd('\\')==Path.GetFullPath(Path.GetTempPath()).TrimEnd('\\')
     &&Path.GetFileName(folder).StartsWith("Fusion632-")){
     for(int retry=0;retry<8;retry++){
      try{Directory.Delete(folder,true);break;}
      catch(IOException){if(!Directory.Exists(folder))break;if(retry==7)throw;Thread.Sleep(250);}
     }
    }
  }
 }
}

