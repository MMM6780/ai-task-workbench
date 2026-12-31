@echo off
setlocal
set "DISPLAYCHECK=%~f0"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; try { $src=[IO.File]::ReadAllText($env:DISPLAYCHECK); Add-Type -TypeDefinition ($src.Substring($src.LastIndexOf('using System;'))); [LinkCheck]::Run() } catch { Write-Host $_.Exception.Message; exit 1 }"
if /i not "%~1"=="--test" pause
exit /b
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.ComponentModel;

public static class LinkCheck {
  [StructLayout(LayoutKind.Sequential)] struct Luid { public uint low; public int high; }
  [StructLayout(LayoutKind.Sequential)] struct Ratio { public uint num,den; public double Hz {get{return den==0?0:(double)num/den;}} }
  [StructLayout(LayoutKind.Sequential)] struct Path {
    public Luid src; public uint sid,sm,sflags;
    public Luid dst; public uint tid,tm,port,rotation,scale; public Ratio refresh;
    public uint scan,available,tflags,flags;
  }
  [StructLayout(LayoutKind.Sequential)] struct Mode {
    public uint kind,id; public Luid adapter; public ulong pixelRate; public Ratio hsync,vsync;
    public uint w,h,totalW,totalH,video,scan;
  }
  [StructLayout(LayoutKind.Sequential)] struct Header {
    public int type,size; public Luid adapter; public uint id;
    public Header(int t,Type s,Luid a,uint i){type=t;size=Marshal.SizeOf(s);adapter=a;id=i;}
  }
  [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct Target {
    public Header head; public uint flags,tech; public ushort maker,model; public uint connector;
    [MarshalAs(UnmanagedType.ByValTStr,SizeConst=64)] public string name;
    [MarshalAs(UnmanagedType.ByValTStr,SizeConst=128)] public string path;
  }
  [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct Source {
    public Header head; [MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)] public string gdi;
  }
  [StructLayout(LayoutKind.Sequential)] struct Color {public Header head; public uint flags,format,bpc;}
  [StructLayout(LayoutKind.Explicit,Size=220)] struct DevMode {
    [FieldOffset(68)] public ushort size;
    [FieldOffset(172)] public uint width;
    [FieldOffset(176)] public uint height;
    [FieldOffset(180)] public uint flags;
    [FieldOffset(184)] public uint hz;
  }
  [DllImport("user32.dll")] static extern int GetDisplayConfigBufferSizes(uint type,out uint pc,out uint mc);
  [DllImport("user32.dll")] static extern int QueryDisplayConfig(uint type,ref uint pc,[Out] Path[] paths,ref uint mc,[Out] Mode[] modes,IntPtr topology);
  [DllImport("user32.dll")] static extern int DisplayConfigGetDeviceInfo(ref Target target);
  [DllImport("user32.dll")] static extern int DisplayConfigGetDeviceInfo(ref Source source);
  [DllImport("user32.dll")] static extern int DisplayConfigGetDeviceInfo(ref Color color);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern bool EnumDisplaySettingsW(string gdi,int index,ref DevMode dm);
  static string Port(uint n) {switch(n){case 5:return "HDMI";case 10:return "DisplayPort";case 11:return "eDP 内屏";case 0x80000000u:return "内屏";case 17:return "间接显示";default:return "接口代码 "+n;}}
  public static void Run(){
    Console.WriteLine("4K 信号检查   |   仅读取本机显示信息，不改设置");
    if(Marshal.SizeOf(typeof(Path))!=72||Marshal.SizeOf(typeof(Mode))!=64)throw new Exception("Windows 显示接口布局不匹配");
    uint pc,mc;int err=GetDisplayConfigBufferSizes(2,out pc,out mc);
    if(err!=0)throw new Win32Exception(err);
    Path[] p=new Path[pc];Mode[] m=new Mode[mc];
    err=QueryDisplayConfig(2,ref pc,p,ref mc,m,IntPtr.Zero);
    if(err!=0)throw new Win32Exception(err);
    bool external=false;
    for(int i=0;i<pc;i++){
      Path a=p[i]; Target t=new Target();t.head=new Header(2,typeof(Target),a.dst,a.tid);
      string name=DisplayConfigGetDeviceInfo(ref t)==0?t.name:"";
      Console.WriteLine("\n{0}    {1}",String.IsNullOrEmpty(name)?"显示器 "+(i+1):name,Port(a.port));
      bool ext=a.port==5||a.port==10;external|=ext;
      bool active=false;Color c=new Color();c.head=new Header(9,typeof(Color),a.dst,a.tid);
      bool color=DisplayConfigGetDeviceInfo(ref c)==0 && c.bpc>0;
      if(a.tm<mc&&m[a.tm].kind==2){
        Mode mode=m[a.tm];double hz=mode.vsync.Hz>0?mode.vsync.Hz:a.refresh.Hz;
        Console.WriteLine("  当前活动信号    {0} × {1}    {2:0.00} Hz",mode.w,mode.h,hz);
        active=mode.w==3840&&mode.h==2160&&Math.Abs(hz-160)<1&&mode.scan==1;
      }else Console.WriteLine("  驱动未提供当前活动信号");
      string[] fmt={"RGB","YCbCr 4:4:4","YCbCr 4:2:2","YCbCr 4:2:0","Intensity"};
      if(color)Console.WriteLine("  当前输出        {0}    {1} bit/通道",c.format<fmt.Length?fmt[c.format]:"未知格式",c.bpc);
      else Console.WriteLine("  驱动未报告色深或色彩格式");
      if(!ext) continue;
      Source s=new Source();s.head=new Header(1,typeof(Source),a.src,a.sid);
      var list=new System.Collections.Generic.List<uint>();
      if(DisplayConfigGetDeviceInfo(ref s)==0&&!String.IsNullOrEmpty(s.gdi)){
        for(int j=0;j<8192;j++){
          DevMode d=new DevMode();d.size=220;
          if(!EnumDisplaySettingsW(s.gdi,j,ref d))break;
          if(d.width==3840&&d.height==2160&&(d.flags&2)==0&&d.hz>1&&!list.Contains(d.hz))list.Add(d.hz);
        }
      }
      list.Sort();Console.WriteLine("  驱动列出的 4K 桌面档位    "+(list.Count==0?"未列出":String.Join(" / ",list)+" Hz"));
      if(active)Console.WriteLine(color&&c.format==0&&c.bpc>=10?"  已报告 4K 160Hz、RGB、至少 10 bit。":"  已报告 4K 160Hz。请单独核对上方的色彩格式和色深。");
      else Console.WriteLine("  尚未确认当前信号达到 4K 160Hz。");
    }
    if(!external)Console.WriteLine("\n未检测到活动的外接 HDMI 或 DP 屏幕。内屏数据不能用于判断外屏。");
    Console.WriteLine("\n请在直接连接显示器的电脑上运行。关闭分屏、避免复制显示，使用扩展或仅外屏。");
    Console.WriteLine("桌面档位可能受缩放或驱动影响。以活动信号为准。本工具不检测 DSC、跳帧或稳定性。");
  }
}
