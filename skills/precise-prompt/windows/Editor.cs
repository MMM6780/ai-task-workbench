using System;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Interop;

internal static class Host {
    [StructLayout(LayoutKind.Sequential)] internal struct Box { public int Left,Top,Right,Bottom; }
    [DllImport("user32.dll")] internal static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out Box r);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h,int index,int val);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder s,int n);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr c);
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr ins, int x,int y,int w,int hgt,uint flags);
    static IntPtr previous;
    static int processId;
    static bool accepted;
    internal static void Dpi() { try { SetProcessDpiAwarenessContext((IntPtr)(-4)); } catch{} }
    internal static double Scale(IntPtr h){try{return Math.Max(1,GetDpiForWindow(h)/96.0);}catch{return 1;}}
    internal static string Title(IntPtr h) {
        StringBuilder text=new StringBuilder(512); GetWindowText(h,text,text.Capacity);return text.ToString();
    }
    internal static bool Current(out IntPtr h,out Box r) {
        h=GetForegroundWindow();r=new Box();
        if (h==IntPtr.Zero || IsIconic(h)) return false;
        int pid; GetWindowThreadProcessId(h,out pid);
        if(h!=previous || processId!=pid) {
            previous=h;processId=pid;accepted=false;
            try {
                using(Process p=Process.GetProcessById(pid)){
                    if (p.ProcessName.Equals("ChatGPT",StringComparison.OrdinalIgnoreCase) || p.ProcessName.Equals("Codex",StringComparison.OrdinalIgnoreCase))
                        accepted=Regex.IsMatch(p.MainModule.FileName,@"\\WindowsApps\\OpenAI\.Codex_[^\\]+\\app\\(ChatGPT|Codex)\.exe$",RegexOptions.IgnoreCase);
                }
            }catch{}
        }
        return accepted && GetWindowRect(h,out r) && r.Right-r.Left>=350 && r.Bottom-r.Top>=300;
    }
    internal static void KeepFocus(Window w){
        var helper=new WindowInteropHelper(w);
        var h=helper.Handle;
        SetWindowLong(h,-20,GetWindowLong(h,-20)|0x08000000|0x80);
        HwndSource.FromHwnd(h).AddHook(NoFocus);
    }
    static IntPtr NoFocus(IntPtr h,int m,IntPtr wp,IntPtr lp,ref bool handled) {
        if(m==0x21){handled=true;return (IntPtr)3;}
        return IntPtr.Zero;
    }
    internal static void Move(Window w,int x,int y){
        IntPtr h=new WindowInteropHelper(w).Handle;
        if(h!=IntPtr.Zero)SetWindowPos(h,IntPtr.Zero,x,y,0,0,0x15);
    }
}

// Input-method adapter. The dock watches only foreground window geometry.
// Fetch the focused plain-text editor exclusively on an explicit user action.
internal sealed class Draft {
    public readonly IntPtr Window;
    public readonly string Id, Text;
    public readonly bool Writable;
    readonly Action<string> write;
    public Draft(IntPtr w,string id,string text,Action<string> action) {
        Window=w;Id=id;Text=text;write=action;Writable=action!=null;
    }
    public static string Normalize(string s){
        return (s??"").Replace("\r\n","\n").Replace('\r','\n').Replace('\u2028','\n').Replace('\u2029','\n').TrimEnd('\n');
    }
    public bool Same(Draft other){
        return other!=null && Window!=IntPtr.Zero && Window==other.Window && Id!="" && Id==other.Id && Text==other.Text;
    }
    public bool Apply(Draft current,string value){
        if(!Same(current) || !current.Writable || String.IsNullOrWhiteSpace(value) || value.Contains("\0")) return false;
        current.write(value);
        return true;
    }
    public static Draft Read(IntPtr expected){
        IntPtr h; Host.Box r;
        if (!Host.Current(out h,out r) || h!=expected) return null;
        AutomationElement e=AutomationElement.FocusedElement;
        if(e==null) return null;
        var info=e.Current;
        if(info.IsPassword||info.IsOffscreen||!info.IsEnabled||!info.HasKeyboardFocus) return null;
        Rect b=info.BoundingRectangle;
        string role=info.ClassName??"";
        bool known=role.IndexOf("ProseMirror",StringComparison.OrdinalIgnoreCase)>=0 ||
                   role.IndexOf("tiptap",StringComparison.OrdinalIgnoreCase)>=0;
        if((!known && info.ControlType!=ControlType.Edit) || b.IsEmpty || b.Width<90 || b.Height<9 ||
           b.Bottom<r.Top+(r.Bottom-r.Top)*.44 || b.Bottom>r.Bottom+3 || b.Left<r.Left-2 ||
           b.Right>r.Right+3 || b.Height>(r.Bottom-r.Top)*.82) return null;
        var frame=e;bool within=false;
        for(int i=0;i<42 && frame!=null;i++) {
            if(frame.Current.NativeWindowHandle==h.ToInt32()){within=true;break;}
            frame=TreeWalker.RawViewWalker.GetParent(frame);
        }
        if(!within) return null;
        object p; ValuePattern vp=null;string value=null;
        if(e.TryGetCurrentPattern(ValuePattern.Pattern,out p)){
            vp=(ValuePattern)p; value=vp.Current.Value;
            if(vp.Current.IsReadOnly)vp=null;
        }
        if(e.TryGetCurrentPattern(TextPattern.Pattern,out p)){
            var tp=(TextPattern)p;
            if(String.IsNullOrEmpty(value))value=tp.DocumentRange.GetText(-1);
            try {
                foreach (var child in tp.DocumentRange.GetChildren()){
                    ControlType type=child.Current.ControlType;
                    if(type==ControlType.Image||type==ControlType.Button||type==ControlType.Hyperlink)return null;
                }
            } catch(NotSupportedException){} catch(InvalidOperationException){} catch(COMException){}
        }
        if(value==null) return null;
        if (value.IndexOf('\uFFFC')!=-1) throw new InvalidOperationException("含非文本对象，请仅复制要翻译的文字。");
        int[] rid=e.GetRuntimeId();
        if(rid==null||rid.Length==0)return null;
        string title=Host.Title(h);
        string identity=String.Join(".",rid.Select(i=>i.ToString()).ToArray())+"|"+title;
        Action<string> setter=null;
        if(vp!=null) setter=delegate(string s){
            if(Host.GetForegroundWindow()!=h || !e.Current.HasKeyboardFocus || Host.Title(h)!=title)
                throw new InvalidOperationException("已切换窗口，未填入。");
            string latest=vp.Current.Value;
            if(Normalize(latest)!=Normalize(value))throw new InvalidOperationException("原话有变化，请重新翻译。");
            vp.SetValue(s);
        };
        return new Draft(h,identity,value,setter);
    }
}
