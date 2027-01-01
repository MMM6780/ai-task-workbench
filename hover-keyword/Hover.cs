using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

// Read-only UI Automation client. Method order follows UIAutomationClient.h.
// The legacy managed UIA wrapper does not expose the DescribedBy relation.
// All unused COM slots are deliberately left as uncalled placeholders.
[StructLayout(LayoutKind.Sequential)]
internal struct Box {
    public int left, top, right, bottom;
    public Rectangle Rect { get { return Rectangle.FromLTRB(left, top, right, bottom); } }
}
[ComImport, Guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface Automation {
    void Slot0(); void Slot1(); void Slot2();
    void Slot3();
    Node FromPoint(Point position);
    void Slot5(); void Slot6(); void Slot7(); void Slot8(); void Slot9(); void Slot10();
    void Slot11(); void Slot12(); Walker RawWalker();
    void Slot14(); void Slot15(); void Slot16(); void Slot17(); void Slot18(); void Slot19();
    Filter ByProperty(int id, [MarshalAs(UnmanagedType.Struct)] object value);
}
[ComImport, Guid("352ffba8-0973-437c-a61f-f64cafd81df9"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface Filter {}
[ComImport, Guid("4042c624-389c-4afc-a630-9df854a541fc"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface Walker {
    Node Parent(Node child);
}
[ComImport, Guid("14314595-b4bc-4055-95f2-58f2e42c9855"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface Nodes {
    int Count();
    Node At(int which);
}
[ComImport, Guid("d22108aa-8ac5-49a5-837b-37bbb3d7591e"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface Node {
    void Slot0(); void Slot1();
    Node First(int scope, Filter filter);
    Nodes All(int scope, Filter filter);
    void Slot4(); void Slot5(); void Slot6();
    [return: MarshalAs(UnmanagedType.Struct)] object Get(int property);
    void Slot8(); void Slot9(); void Slot10(); void Slot11(); void Slot12(); void Slot13();
    void Slot14(); void Slot15(); void Slot16();
    int Pid(); int ControlType(); void Slot19();
    [return: MarshalAs(UnmanagedType.BStr)] string Name();
    void Slot21(); void Slot22(); void Slot23(); void Slot24(); void Slot25();
    [return: MarshalAs(UnmanagedType.BStr)] string Id();
    void Slot27();
    [return: MarshalAs(UnmanagedType.BStr)] string Help();
    void Slot29(); void Slot30(); void Slot31(); void Slot32(); void Slot33(); void Slot34();
    int Offscreen();
    void Slot36(); void Slot37(); void Slot38(); void Slot39();
    Box Bounds();
    Node LabelledBy();
    [return: MarshalAs(UnmanagedType.BStr)] string Role();
    void Slot43(); void Slot44(); void Slot45();
    Nodes DescribedBy();
}

internal static class Native {
    [DllImport("user32.dll")] internal static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] internal static extern bool GetCursorPos(out Point pt);
    [DllImport("user32.dll")] internal static extern IntPtr WindowFromPoint(Point pt);
    [DllImport("user32.dll")] internal static extern IntPtr GetAncestor(IntPtr hwnd, uint what);
    [DllImport("user32.dll")] internal static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    [DllImport("user32.dll")] internal static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] internal static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] internal static extern uint GetDpiForWindow(IntPtr hwnd);
    internal static bool IsCodex(IntPtr hwnd) {
        if (hwnd == IntPtr.Zero) return false;
        int pid;
        GetWindowThreadProcessId(hwnd, out pid);
        try {
            using (Process p = Process.GetProcessById(pid)) {
                if (!String.Equals(p.ProcessName, "ChatGPT", StringComparison.OrdinalIgnoreCase) &&
                    !String.Equals(p.ProcessName, "Codex", StringComparison.OrdinalIgnoreCase)) return false;
                string path = p.MainModule.FileName;
                return Regex.IsMatch(path, @"\\WindowsApps\\OpenAI\.Codex_[^\\]+\\app\\(ChatGPT|Codex)\.exe$",
                    RegexOptions.CultureInvariant | RegexOptions.IgnoreCase);
            }
        } catch { return false; }
    }
    internal static bool Over(IntPtr hwnd, Point pt) {
        return hwnd != IntPtr.Zero && GetForegroundWindow() == hwnd &&
               GetAncestor(WindowFromPoint(pt), 2) == hwnd;
    }
    internal static double Scale(IntPtr hwnd) {
        try { return Math.Max(1.0, GetDpiForWindow(hwnd) / 96.0); } catch { return 1; }
    }
}

internal sealed class Hint {
    internal Rectangle Mark, Card;
    internal string Word;
}

internal sealed class Reader {
    const int Descendants = 4, Button = 50000, Text = 50020, Tooltip = 50022;
    readonly Automation ui;
    readonly Walker walker;
    readonly Filter textNodes;
    internal static readonly Regex TickName = new Regex(
        @"^(?:跳转到用户消息\s*[\d,，]+(?:，已收藏此轮对话)?|Jump to user message\s+[\d,]+(?:, bookmarked turn)?)$",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    internal Reader() {
        ui = (Automation)Activator.CreateInstance(Type.GetTypeFromCLSID(
            new Guid("e22ad333-b25f-460c-83d0-0581107395c9")));
        walker = ui.RawWalker();
        textNodes = ui.ByProperty(30003, Text);
    }

    static bool Shape(Rectangle b) {
        return b.Height >= 3 && b.Height < 90 && b.Width >= 12 && b.Width < 260 &&
            b.Width >= b.Height * 2 && b.Width <= b.Height * 6;
    }
    static bool Adjacent(Rectangle m, Rectangle c) {
        return c.Width >= 64 && c.Width <= 36*m.Width && c.Height >= m.Height &&
            c.Height <= 55*m.Height && c.Left >= m.Right - m.Width/2 &&
            c.Left < m.Right + 2*m.Width && c.Top <= m.Bottom + m.Height &&
            c.Bottom >= m.Top - m.Height;
    }
    Node CardNear(IntPtr hwnd, Node tick, Rectangle marker, string name, Point pt) {
        // aria-describedby is added only to the tick with an open preview.
        try {
            Nodes related = tick.DescribedBy();
            int n = related == null ? 0 : Math.Min(4, related.Count());
            for (int i = 0; i < n; i++) {
                Node c = related.At(i);
                if (c != null && Adjacent(marker, c.Bounds().Rect)) return c;
            }
        } catch (COMException) {}
        // Some Electron versions expose DOM ids or the ARIA role instead.
        // Inspect only the point beside the known tick. Do not scan the document.
        Point test = new Point(marker.Right + Math.Max(10, marker.Width / 2), pt.Y);
        if (!Native.Over(hwnd, test)) return null;
        string id = tick.Id() ?? "";
        bool tagged = id.EndsWith("-marker", StringComparison.Ordinal);
        Node hit = ui.FromPoint(test);
        for (int i = 0; i < 12 && hit != null; i++, hit = walker.Parent(hit)) {
            Rectangle r = hit.Bounds().Rect;
            if (!Adjacent(marker, r)) continue;
            if (tagged && hit.Id() == id.Substring(0, id.Length - 7)) return hit;
            string role = hit.Role();
            if (role != "dialog" && role != "tooltip" && hit.ControlType() != Tooltip) continue;
            if (tagged || hit.Name() == name) return hit;
            Node label = hit.LabelledBy();
            if (label != null && label.Name() == name) return hit;
        }
        return null;
    }
    static string Trim(string value, int max) {
        if (String.IsNullOrWhiteSpace(value)) return "";
        return (value.Length > max ? value.Substring(0, max) : value).Trim();
    }
    internal static bool Skip(string s) {
        return s.Length == 0 || s == "正在加载预览" || s == "预览不可用" || s == "（无内容）" ||
            s == "Preview unavailable" || s == "Loading preview" || s == "(No content)" ||
            s == "收藏此轮对话" || s == "移除收藏" || s == "Bookmark turn" || s == "Remove bookmark" ||
            TickName.IsMatch(s);
    }
    internal Hint Read(IntPtr hwnd, Point pt) {
        if (!Native.Over(hwnd, pt)) return null;
        Node tick = ui.FromPoint(pt);
        for (int i = 0; i < 4 && tick != null; i++) {
            if (tick.ControlType() == Button) break;
            tick = walker.Parent(tick);
        }
        if (tick == null || tick.ControlType() != Button) return null;
        Rectangle marker = tick.Bounds().Rect;
        if (!Shape(marker) || !marker.Contains(pt)) return null;
        string name = tick.Name() ?? "";
        if (!TickName.IsMatch(name)) return null;
        Node card = CardNear(hwnd, tick, marker, name, pt);
        if (card == null || !Native.Over(hwnd, pt)) return null;
        Rectangle region = card.Bounds().Rect;
        if (!Adjacent(marker, region)) return null;
        string question = "";
        StringBuilder reply = new StringBuilder();
        Nodes parts = card.All(Descendants, textNodes);
        int count = parts == null ? 0 : Math.Min(18, parts.Count());
        for (int i = 0; i < count && reply.Length < 850; i++) {
            Node el = parts.At(i);
            string part = Trim(el.Name(), 1400);
            if (Skip(part)) continue;
            if (question.Length == 0) question = part;
            else reply.Append(part).Append(' ');
        }
        if (question.Length == 0) {
            string description = Trim(tick.Help(), 1400);
            if (Skip(description)) description = Trim(tick.Get(30159) as string, 1400);
            if (Skip(description)) return null;
            question = description;
        }
        string word = Topic.Pick(question, reply.ToString());
        if (String.IsNullOrWhiteSpace(word) || word.Length > 12) return null;
        return new Hint { Mark = marker, Card = region, Word = word };
    }
}

internal sealed class Badge : Form {
    const int WsNoActivate = 0x08000000, WsToolWindow = 0x80, WsTransparent = 0x20, WsLayered = 0x80000;
    const int WmNcHitTest = 0x84, WmMouseActivate = 0x21;
    string word = "";
    Font face;
    float scale;
    readonly Color ink = Color.FromArgb(27, 48, 65);
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get {
            CreateParams p = base.CreateParams;
            p.ExStyle |= WsNoActivate | WsToolWindow | WsTransparent | WsLayered;
            return p;
        }
    }
    protected override void WndProc(ref Message m) {
        if (m.Msg == WmNcHitTest) { m.Result = new IntPtr(-1); return; }
        if (m.Msg == WmMouseActivate) { m.Result = new IntPtr(3); return; }
        base.WndProc(ref m);
    }
    internal Badge() {
        FormBorderStyle = FormBorderStyle.None;
        AutoScaleMode = AutoScaleMode.None;
        StartPosition = FormStartPosition.Manual;
        ShowInTaskbar = false;
        BackColor = ink;
        Opacity = 0.985;
        DoubleBuffered = true;
        TopMost = true;
    }
    internal static Rectangle Place(Rectangle card, Rectangle area, Size sz, int gap) {
        int left = Math.Max(area.Left, Math.Min(card.Left + gap, area.Right - sz.Width));
        int y = card.Top - gap - sz.Height;
        if (y < area.Top) y = card.Bottom + gap;
        if (y + sz.Height > area.Bottom || y < area.Top) return Rectangle.Empty;
        return new Rectangle(left, y, sz.Width, sz.Height);
    }
    internal void Present(Hint hint, float s) {
        bool redraw = hint.Word != word || s != scale;
        if (s != scale) {
            if (face != null) face.Dispose();
            scale = s;
            face = new Font("Microsoft YaHei UI", 12.5f * s, FontStyle.Bold, GraphicsUnit.Pixel);
        }
        word = hint.Word;
        Size size = TextRenderer.MeasureText(word, face, Size.Empty, TextFormatFlags.NoPadding);
        size.Width += (int)Math.Round(29 * s);
        size.Height = Math.Max(size.Height + (int)(7*s), (int)(25*s));
        Rectangle place = Place(hint.Card, Screen.FromRectangle(hint.Card).WorkingArea, size, (int)(5*s));
        if (place.IsEmpty || place.IntersectsWith(hint.Mark)) { Hide(); return; }
        if (Bounds != place) Bounds = place;
        if (redraw) {
            using (GraphicsPath round = new GraphicsPath()) {
                int d = (int)(14*s);
                round.AddArc(0,0,d,d,180,90);
                round.AddArc(Width-d,0,d,d,270,90);
                round.AddArc(Width-d,Height-d,d,d,0,90);
                round.AddArc(0,Height-d,d,d,90,90);
                round.CloseFigure();
                Region = new Region(round);
            }
            Invalidate();
        }
        if (!Visible) Show();
    }
    protected override void OnPaint(PaintEventArgs e) {
        base.OnPaint(e);
        if (face == null) return;
        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        using (Brush dot = new SolidBrush(Color.FromArgb(104, 230, 198))) {
            e.Graphics.FillEllipse(dot, 8*scale, Height/2f - scale*2.5f, 5*scale, 5*scale);
        }
        int x = (int)(18*scale);
        TextRenderer.DrawText(e.Graphics, word, face, new Rectangle(x, 0, Width-x, Height), Color.White,
            TextFormatFlags.NoPadding | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix | TextFormatFlags.VerticalCenter);
    }
    protected override void Dispose(bool disposing) {
        if (disposing && face != null) { face.Dispose(); face = null; }
        base.Dispose(disposing);
    }
}

internal sealed class HoverContext : ApplicationContext {
    // One session-local health bit, never the contents of a preview.
    internal const string Displayed = @"Local\CodexHoverKeywordRendered";
    readonly EventWaitHandle rendered = new EventWaitHandle(false, EventResetMode.ManualReset, Displayed);
    readonly NotifyIcon tray;
    readonly Badge badge = new Badge();
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    readonly AutoResetEvent pending = new AutoResetEvent(false);
    readonly object gate = new object();
    readonly Stopwatch clock = Stopwatch.StartNew();
    IntPtr foreground, requestWindow;
    Point last, requestPoint;
    int revision, requestId;
    volatile bool quitting;
    bool supported, busy;
    Rectangle marker;
    long next, shown;

    internal HoverContext() {
        IntPtr createHandle = badge.Handle;
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add("退出悬停关键词", null, delegate { ExitThread(); });
        tray = new NotifyIcon { Icon = SystemIcons.Information, Text = "Codex 悬停关键词 · 右键退出",
            ContextMenuStrip = menu, Visible = true };
        Thread thread = new Thread(Worker) { IsBackground = true, Name = "Codex hover UIA" };
        thread.SetApartmentState(ApartmentState.MTA);
        thread.Start();
        timer.Interval = 30;
        timer.Tick += Tick;
        timer.Start();
    }
    void Worker() {
        Reader reader = null;
        while (!quitting) {
            pending.WaitOne();
            if (quitting) return;
            int id; Point point; IntPtr hwnd;
            lock (gate) { id = requestId; hwnd = requestWindow; point = requestPoint; }
            Hint hint = null;
            try {
                if (reader == null) reader = new Reader();
                hint = reader.Read(hwnd, point);
            } catch (Exception) { reader = null; }
            if (quitting) return;
            try { badge.BeginInvoke(new Action(delegate { Done(id, hwnd, hint); })); }
            catch (InvalidOperationException) { return; }
        }
    }
    void Done(int id, IntPtr hwnd, Hint hint) {
        busy = false;
        if (id != revision || quitting) return;
        Point now;
        if (hint == null || !Native.GetCursorPos(out now) || !hint.Mark.Contains(now) ||
            !Native.Over(hwnd, now) || Control.MouseButtons != MouseButtons.None) {
            marker = Rectangle.Empty;
            badge.Hide();
            return;
        }
        marker = hint.Mark;
        shown = clock.ElapsedMilliseconds;
        next = shown + 340;
        badge.Present(hint, (float)Native.Scale(hwnd));
        if (badge.Visible) rendered.Set();
    }
    void ResetHover() {
        revision++;
        marker = Rectangle.Empty;
        if (badge.Visible) badge.Hide();
    }
    void Tick(object sender, EventArgs args) {
        long now = clock.ElapsedMilliseconds;
        IntPtr hwnd = Native.GetForegroundWindow();
        if (hwnd != foreground) {
            ResetHover();
            foreground = hwnd;
            supported = Native.IsCodex(hwnd);
            last = new Point(Int32.MinValue, Int32.MinValue);
        }
        if (!supported) return;
        Point pt;
        if (!Native.GetCursorPos(out pt) || !Native.Over(hwnd, pt) || Control.MouseButtons != MouseButtons.None) {
            ResetHover();
            return;
        }
        if (badge.Visible && (!marker.Contains(pt) || now - shown > 1200)) ResetHover();
        if (pt != last) {
            last = pt;
            if (!marker.Contains(pt)) { revision++; next = now + 80; }
        }
        if (busy || now < next) return;
        next = now + 200;
        busy = true;
        lock (gate) { requestId = revision; requestWindow = hwnd; requestPoint = pt; }
        pending.Set();
    }
    protected override void ExitThreadCore() {
        quitting = true;
        pending.Set();
        timer.Stop();
        timer.Dispose();
        tray.Visible = false;
        tray.ContextMenuStrip.Dispose();
        tray.Dispose();
        badge.Dispose();
        rendered.Dispose();
        base.ExitThreadCore();
    }
}

internal static class Hover {
    static int SelfTest() {
        Rectangle card = new Rectangle(200, 110, 330, 100), area = new Rectangle(0, 0, 800, 600);
        Size size = new Size(100, 27);
        bool ok = Reader.TickName.IsMatch("跳转到用户消息 11") &&
            Reader.TickName.IsMatch("跳转到用户消息 8，已收藏此轮对话") &&
            Reader.TickName.IsMatch("Jump to user message 7, bookmarked turn") &&
            !Reader.TickName.IsMatch("用户消息") && Reader.Skip("正在加载预览") &&
            Badge.Place(card, area, size, 5).Bottom == 105 &&
            Badge.Place(new Rectangle(5, 0, 200, 150), area, size, 5).Top == 155 &&
            Topic.Pick("键盘和显示器选型", "") == "配件选型" &&
            Topic.Pick("给预览加关键词", "悬停显示") == "悬停关键词" &&
            Topic.Pick("请翻译简历", "") == "简历翻译" &&
            Topic.Pick("文档备份", "") == "文档备份" &&
            Topic.Pick("如何安装？", "插件说明") == "插件安装" &&
            Topic.Pick("请比较硬盘和内存", "硬盘") == "硬盘对比" &&
            Topic.Pick("表格里的网址 https://example.invalid/安装", "") == "表格" &&
            String.IsNullOrEmpty(Topic.Pick("https://example.invalid/备份", "")) &&
            String.IsNullOrEmpty(Topic.Pick("123456789", "")) &&
            String.IsNullOrEmpty(Topic.Pick("", ""));
        Console.WriteLine(ok ? "PASS" : "FAIL");
        return ok ? 0 : 1;
    }
    [STAThread]
    static int Main(string[] args) {
        try { Native.SetProcessDpiAwarenessContext(new IntPtr(-4)); }
        catch (EntryPointNotFoundException) { Native.SetProcessDPIAware(); }
        if (args.Length != 0) {
            if (args[0] == "--self-test") return SelfTest();
            if (args[0] == "--status") {
                try {
                    using (EventWaitHandle rendered = EventWaitHandle.OpenExisting(HoverContext.Displayed))
                        Console.WriteLine(rendered.WaitOne(0) ? "running, badge rendered" : "running, waiting for preview");
                    return 0;
                } catch (WaitHandleCannotBeOpenedException) { Console.WriteLine("inactive"); return 1; }
            }
            return 2;
        }
        bool owns;
        using (Mutex one = new Mutex(true, @"Local\CodexHoverKeywordUserRail", out owns)) {
            if (!owns) return 0;
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new HoverContext());
        }
        return 0;
    }
}
