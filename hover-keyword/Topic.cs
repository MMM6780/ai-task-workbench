using System;
using System.Text.RegularExpressions;

// In-process only. Labels are composed solely from this vocabulary, never copied
// from a conversation, a path, a number, or a potentially identifying name.
public static class Topic
{
    private sealed class Term
    {
        public readonly string Label;
        public readonly string[] Keys;
        public readonly bool Part;
        public Term(string row)
        {
            string[] fields = row.Split('|');
            Part = fields[0][0] == '*';
            Label = fields[0].TrimStart('*');
            fields[0] = Label;
            Keys = fields;
        }

        public int Find(string text)
        {
            int position = -1;
            foreach (string word in Keys)
            {
                int index = text.IndexOf(word, StringComparison.OrdinalIgnoreCase);
                if (index >= 0 && (position < 0 || index < position)) position = index;
            }
            return position;
        }
    }

    private static Term[] Terms(params string[] rows)
    {
        return Array.ConvertAll(rows, delegate(string row) { return new Term(row); });
    }

    // Prefer the requested outcome over incidental verbs such as "look for" or "check".
    private static readonly Term[] Actions = Terms(
        "关键词|关键字|提炼主题", "合并付款|一次付款|一起付款|一笔付|合并结算|一次结算|统一付款|合并支付",
        "选型|哪个型号|型号选择|哪款合适", "比价|哪个便宜|哪家便宜|最低价|历史价",
        "验货|验收|验机", "退换|退货|换货|退款", "加购|加入购物车|加到购物车|放进购物车",
        "清单|列举|列出来|列一下|一览|列出所有|哪些没买|还缺哪些",
        "对比|比较|区别|差异|哪个更|哪一个更|哪个好", "选购|推荐|怎么买|买哪个|买哪款|选哪个|怎么选",
        "价格|多少钱|多少元|报价|总价|花费|原价|实付", "购买|已购|买到了|买下|买过",
        "翻译|译成|翻成|英译|中译", "润色|改写|优化措辞|美化文字|重写",
        "摘要|总结|概括|提炼|梳理要点|简述", "校对|纠错|错别字", "排版|格式调整",
        "排错|报错|排查|出错|错误|失败|异常|无法运行|打不开|连不上|崩溃|故障|bug",
        "修复|修好|修一下", "审查|评审|审核|检查风险|审阅|审计",
        "统计|求和|汇总|合计|计算一下", "分析|解读|评估", "转换|转成|转为|转格式|导成",
        "导出|另存为", "导入", "可视化|画图|绘图|做图", "备份", "恢复|还原|找回",
        "卸载|移除", "安装|装一下", "部署|上线", "配置|设置|配好|搭建", "连接|接线|布线|接法|怎么接",
        "更新|升级", "测试|实测|测速", "优化|提速", "设计", "调研|检索|查资料|搜集",
        "计划|规划|安排|排期", "整理|归类|归档|分类", "撰写|起草|写一份|帮我写|拟一份",
        "生成|制作|做一个|画一个", "修改|改动|更改|编辑", "筛选|筛一下", "查找|搜索|找一找|帮我找|帮我搜");

    // Asterisk denotes a workstation component. Several distinct components
    // in a selection request call for an umbrella topic rather than a single item.
    private static readonly Term[] Subjects = Terms(
        "验货宝", "购物车", "订单|快递|物流", "发票", "售后|保修", "采购台|采购平台",
        "*显示器|显示屏", "*主机|迷你电脑|准系统", "*硬盘|固态盘|ssd", "*内存|ram条",
        "*线材|网线|连接线|视频线|数据线|电源线|线缆", "*显卡|gpu", "*处理器|cpu",
        "*键鼠|键盘|鼠标", "*路由器|路由", "*电源|供电", "电池|续航", "屏幕",
        "平板|ipad", "笔记本|笔电", "手机", "相机", "耳机", "打印机", "工作站", "电脑",
        "校园网", "局域网", "网络|双网|组网|wifi|wi-fi|以太网|上网", "远程桌面|远控",
        "文件共享|共享文件", "键鼠共享|kvm", "接口|type-c|usb-c|hdmi|雷电口|api", "蓝牙",
        "刻度|时间轴|时间线", "悬停卡片|悬浮卡片|悬浮窗", "侧边栏|侧栏", "快捷键", "通知", "提醒|闹钟",
        "插件|扩展程序|浏览器扩展", "浏览器|chrome|edge浏览器", "技能|skill", "脚本", "命令行|终端",
        "数据库|sql", "代码|程序|源码|函数", "依赖|软件包", "项目", "性能", "测试用例", "日志",
        "系统|windows|linux|macos", "模型|大模型", "提示词|prompt", "自动化", "版本|git分支",
        "表格|excel|xlsx|csv|工作表|电子表|单元格", "数据|数据集", "图表|曲线图|柱状图", "报表|财报",
        "文档|word文档", "演示稿|幻灯片|ppt", "PDF", "简历", "邮件|电子信", "合同|协议书",
        "会议纪要|会议记录", "会议|开会", "公告|通告", "报告", "方案", "文案", "文章",
        "论文", "文献", "教材", "课程", "考试", "试题|习题", "笔记", "日程|日历", "行程|旅行|旅游",
        "路线|导航", "酒店|住宿", "机票|航班", "预算", "账单|流水", "费用|成本", "清单", "视频", "音频|录音", "字幕",
        "图片|图像|照片|截图", "海报", "图标", "网页|网站", "界面|页面", "文件夹|目录", "文件",
        "链接|直链|网址", "字体", "配件|零件", "采购", "设备", "账号|账户", "权限", "登录|登陆",
        "树莓派|raspberry pi", "单片机|stm32", "电路板|pcb", "原理图", "电路", "传感器",
        "仓库|github", "合并请求|拉取请求", "模板", "交接", "会话|聊天记录|上下文", "平台",
        "服务器", "域名", "容器|docker", "环境变量", "编译", "编程", "带宽", "流量卡", "续费",
        "视频剪辑", "绘画", "动画", "建模", "配色", "音量", "讲稿", "教案", "笔试", "面试",
        "实验", "毕业设计", "答辩", "报销", "清理", "磁盘", "分区", "驱动", "分辨率", "刷新率");

    private static readonly Regex Private = new Regex(
        @"(?:https?://|www\.)\S+|(?<!\S)\S+@\S+|(?:[a-z]:[\\/]|/users/|/home/)\S+|[a-z0-9_-]{24,}",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    private static readonly Regex FollowUp = new Regex(
        @"^(?>请|帮我|给我|再|就|继续|这个|那个|这款|哪个|哪一个|怎么|如何|什么|你|我|的|呢|啊|吧|好|行|可以|了|看|找|查|搜|一下|下|去|买|多少钱|最高|多少|是|[\s\p{P}])*$");

    private static string Clean(string s)
    {
        if (String.IsNullOrWhiteSpace(s)) return "";
        if (s.Length > 1400) s = s.Substring(0, 1400);
        return Private.Replace(s, " ").Trim();
    }

    private static string ActionOf(string s)
    {
        // Avoid treating a verb embedded in the name of a tool as a request.
        s = s.Replace("验货宝", "").Replace("连接线", "").Replace("测试用例", "");
        foreach (Term a in Actions) if (a.Find(s) >= 0) return a.Label;
        return "";
    }

    private static string SubjectOf(string s, string hint, string action)
    {
        int best = Int32.MinValue, parts = 0;
        string label = "";
        foreach (Term t in Subjects)
        {
            int pos = t.Find(s);
            if (pos < 0 || action == t.Label) continue;
            if (t.Part) parts++;
            // Early, specific terms repeated in both messages usually identify the object.
            int score = -Math.Min(pos, 200) + Math.Min(4, t.Label.Length) * 5;
            if (hint.Length > 0 && t.Find(hint) >= 0) score += 32;
            if (t.Label == "设备" || t.Label == "项目" || t.Label == "方案") score -= 24;
            if (action == "导出" && t.Label == "字幕") score += 15;
            if (score > best) { best = score; label = t.Label; }
        }
        if (parts >= 2 && (action == "选型" || action == "选购" || action == "清单" || action == "比价"))
            return "配件";
        return label;
    }

    public static string Pick(string question, string reply)
    {
        string q = Clean(question), r = Clean(reply);
        if (q.Length == 0 && r.Length == 0) return "";
        if (q.Contains("哪些没买") || q.Contains("还没买") || q.Contains("还缺哪些")) return "待购清单";
        string a = ActionOf(q);
        if (a == "合并付款") return a;
        if (a == "关键词" && q.Contains("刻度")) return "刻度关键词";
        if (a == "关键词" && (q.Contains("悬停") || q.Contains("光标") || q.Contains("格子") || r.Contains("悬停"))) return "悬停关键词";
        if (q.Contains("刷新率")) return "刷新率";
        if (q.Contains("验货宝")) return "验货宝";
        if (q.Contains("备用") && (q.Contains("线材") || q.Contains("网线"))) return "备用线材";
        if (q.Contains("转接线") || q.Contains("转接板")) return "转接方案";
        if (q.Contains("挑选线材") || q.Contains("选线")) return "线材选型";
        if (q.Contains("校园网") && (q.Contains("路由") || q.Contains("两个网络"))) return "双网配置";
        if (q.Contains("上传") && (q.Contains("仓库") || q.Contains("github"))) return "仓库发布";
        if (q.Contains("平台") && q.Contains("模板")) return "搭建模板";
        if (q.Contains("链接") && q.Contains("纯文本")) return "链接整理";
        bool follow = FollowUp.IsMatch(q);
        bool search = follow && (q.Contains("找") || q.Contains("搜") || q.Contains("查"));
        string s = SubjectOf(q, r, a);
        if (s.Length == 0 || s == "设备" || s == "方案")
        {
            string inferred = SubjectOf(r, "", a);
            if (inferred.Length > 0) s = inferred;
        }
        if (search && s.Length > 0) a = "查找";
        if (s.Length == 0) return a == "查找" || a == "生成" || a == "修改" ? "" : a;
        if (a.Length == 0 && follow) a = ActionOf(r);
        if (a.Length == 0 || s.Contains(a) || a.Contains(s)) return s.Length >= a.Length ? s : a;
        if (s == "购物车" && a == "加购") return q.Contains("批量") ? "批量加购" : "商品加购";
        if (s == "线材" && a == "连接") return "线材接法";
        if (a == "查找" && (r.Contains("闲鱼") || r.Contains("包邮") || r.Contains("在售"))) a = "选购";
        return s.Length + a.Length <= 6 ? s + a : s;
    }
}
