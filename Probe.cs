using System;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
class Probe {
 [STAThread] static void Main(){
 var r=new Reactor{Background=Brushes.MidnightBlue}; r.Density(9000);r.Frame(.2,"idle",null,0,false,1);
 r.Measure(new Size(920,660));r.Arrange(new Rect(0,0,920,660));r.UpdateLayout();
 var b=new RenderTargetBitmap(920,660,96,96,PixelFormats.Pbgra32);b.Render(r);
 var e=new PngBitmapEncoder();e.Frames.Add(BitmapFrame.Create(b));using(var f=File.Create("probe.png"))e.Save(f);
 }
}

