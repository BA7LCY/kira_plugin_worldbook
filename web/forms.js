/* Per-template form definitions follow the AstrBot worldbook schema,
   except fixed entries deliberately have no priority control. */
(function () {
  "use strict";

  var FIELD_META = {
    name: { type: "text" },
    enabled: { type: "switch" },
    priority: { type: "int", slider: { min: 0, max: 100, step: 1 } },
    scope: { type: "list" },
    keywords: { type: "list" },
    cron: { type: "text", placeholder: "* 8-18 * * *" },
    holiday_filter: { type: "select", options: ["ignore", "workday", "holiday"] },
    duration: { type: "int", slider: { min: 0, max: 600, step: 10 }, unit: { zh: "秒", en: "s" } },
    "chance.duration": {
      type: "int",
      slider: { min: 0, max: 600, step: 10 },
      unit: { zh: "秒", en: "s" }
    },
    times: { type: "int", slider: { min: 0, max: 10, step: 1 } },
    probability: { type: "float", slider: { min: 0, max: 1, step: 0.001 } },
    content: { type: "textarea" }
  };

  var DEFAULTS = {
    default: {
      name: "", enabled: true, priority: 50, scope: [], keywords: [], cron: "",
      holiday_filter: "ignore", duration: 180, times: 5, probability: 1, content: ""
    },
    common: {
      name: "", enabled: true, priority: 50, scope: [], keywords: [], cron: "",
      holiday_filter: "ignore", duration: 180, times: 5, probability: 1, content: ""
    },
    resident: {
      name: "", enabled: true, priority: 10, scope: [], keywords: [".*"], cron: "",
      holiday_filter: "ignore", duration: 0, times: 0, probability: 1, content: ""
    },
    chance: {
      name: "", enabled: true, priority: 30, scope: [], keywords: [".*"], cron: "",
      holiday_filter: "ignore", duration: 180, times: 1, probability: 0.05, content: ""
    },
    schedule: {
      name: "", enabled: true, priority: 90, scope: [], keywords: [], cron: "0 0 * * *",
      holiday_filter: "ignore", duration: 86400, times: 0, probability: 1, content: ""
    },
    group: {
      name: "", enabled: true, priority: 110, scope: [], keywords: [".*"], cron: "",
      holiday_filter: "ignore", duration: 0, times: 0, probability: 1, content: ""
    },
    user: {
      name: "", enabled: true, priority: 120, scope: [], keywords: [".*"], cron: "",
      holiday_filter: "ignore", duration: 0, times: 0, probability: 1, content: ""
    }
  };

  var TEMPLATES = [
    {
      id: "default",
      label: { zh: "通用条目", en: "General entry" },
      hint: { zh: "", en: "" },
      fields: [
        ["name", "名称", "Name", "条目的唯一标识, 用于管理和命令操作", "Unique entry name used by the list and management actions"],
        ["enabled", "启用", "Enabled", "总开关关闭后条目完全不参与判断", "When off the entry takes no part in activation"],
        ["priority", "优先级", "Priority", "多个条目同时生效时的注入顺序, 数字越小越靠前", "Injection order when several entries are active; lower numbers come first"],
        ["scope", "生效范围", "Scope", "限制条目在哪些对话中生效, 可填写会话ID、群组ID或用户ID, 填 admin 表示仅管理员可用, 留空表示不限制", "Restrict the entry to session, group or user IDs; admin means administrators only; empty means unrestricted"],
        ["keywords", "正则触发", "Regex triggers", "触发方式1: 当消息包含这些关键词或匹配正则表达式时触发条目，留空则禁用此方式", "Trigger 1: fire when the message matches any keyword or regular expression; empty disables it"],
        ["cron", "定时触发", "Cron trigger", "触发方式2: 使用 Cron 表达式（分 时 日 月 周），到达时间点后触发条目，留空则禁用此方式", "Trigger 2: fire at the time points of a five-field cron expression; empty disables it"],
        ["duration", "生效时长", "Active duration", "条目触发后可持续生效的时间（秒）设为 0 表示永久", "How long the entry stays active after it fires, in seconds; 0 means forever"],
        ["times", "生效次数", "Inject count", "在一次触发周期内最多生效的次数。达到上限后不再生效", "Maximum injections in one activation window; it stops once the limit is reached"],
        ["probability", "生效概率", "Trigger probability", "在满足所有条件后, 最终生效的概率常用于随机事件", "Probability of firing once every other condition is met; useful for random events"],
        ["content", "注入内容", "Injected content", "条目生效时注入到模型中的规则或设定内容", "Rules or lore injected into the model while the entry is active"]
      ]
    },
    {
      id: "common",
      label: { zh: "常用条目", en: "Common entry" },
      hint: { zh: "", en: "" },
      fields: [
        ["name", "名称", "Name", "条目的唯一标识, 用于管理和命令操作", "Unique entry name used by the list and management actions"],
        ["enabled", "启用", "Enabled", "总开关关闭后条目完全不参与判断", "When off the entry takes no part in activation"],
        ["priority", "优先级", "Priority", "多个条目同时生效时的注入顺序, 数字越小越靠前", "Injection order when several entries are active; lower numbers come first"],
        ["keywords", "正则触发", "Regex triggers", "触发方式1: 当消息包含这些关键词或匹配正则表达式时触发条目，留空则禁用此方式", "Trigger 1: fire when the message matches any keyword or regular expression; empty disables it"],
        ["content", "提示词", "Prompt", "条目生效时注入到模型中的规则或设定内容", "Rules or lore injected into the model while the entry is active"]
      ]
    },
    {
      id: "resident",
      label: { zh: "固定条目", en: "Resident entry" },
      hint: { zh: "基础设定不计入日程/随机上限，按名称固定排序，无优先级", en: "Background lore is outside the schedule/random limit and uses fixed name order, not priority" },
      fields: [
        ["name", "名称", "Name", "条目的唯一标识, 用于管理和命令操作。固定条目通常用于全局或长期设定, 名称建议简短明确", "Unique entry name; resident entries hold global or long-term settings, so keep the name short and clear"],
        ["enabled", "启用", "Enabled", "总开关关闭后。该固定条目将不再对任何模型请求生效", "When off the resident entry no longer applies to any model request"],
        ["content", "提示词", "Prompt", "在每一次模型请求中都会注入的长期设定内容, 例如角色性格、行为准则、背景规则等", "Long-term settings injected into every model request, such as character traits, rules of conduct or background lore"]
      ]
    },
    {
      id: "chance",
      label: { zh: "随机条目", en: "Chance entry" },
      hint: { zh: "随机生效的事件", en: "A randomly triggered event" },
      fields: [
        ["name", "名称", "Name", "条目的唯一标识, 用于管理和命令操作随机条目通常表示一个具体的随机事件或彩蛋", "Unique entry name; a chance entry usually describes one random event or easter egg"],
        ["enabled", "启用", "Enabled", "总开关关闭后该随机条目将完全不参与判断, 也不会生效", "When off the chance entry takes no part in activation"],
        ["priority", "优先级", "Priority", "随机条目通常用于短暂插入的事件, 设置偏高一点的优先级", "Chance entries are short-lived events, so give them a slightly higher priority"],
        ["scope", "生效范围", "Scope", "限制条目在哪些对话中生效, 可填写会话ID、群组ID或用户ID, 填 admin 表示仅管理员可用, 留空表示不限制", "Restrict the entry to session, group or user IDs; admin means administrators only; empty means unrestricted"],
        ["duration", "生效时长", "Active duration", "随机事件在成功生效后, 可持续影响模型的时间长度（秒）", "How long the random event keeps affecting the model after it fires, in seconds"],
        ["times", "生效次数", "Inject count", "该随机事件在一次触发周期内，最多允许生效的次数。达到上限后将不再生效", "Maximum injections in one activation window; it stops once the limit is reached"],
        ["probability", "生效概率", "Trigger probability", "在满足其他条件后, 该随机事件最终发生的概率， 此处定义了随机时间的发生概率", "Probability of the random event after the other conditions are met"],
        ["content", "提示词（注入内容）", "Prompt (injected content)", "随机事件发生时注入到模型中的内容, 例如彩蛋提示、随机剧情或临时规则", "Content injected when the random event fires, such as an easter egg, a plot twist or a temporary rule"]
      ]
    },
    {
      id: "schedule",
      label: { zh: "日程条目", en: "Schedule entry" },
      hint: { zh: "用于注入周期性事件", en: "Injects recurring events" },
      fields: [
        ["name", "日程名称", "Schedule name", "用于标识该日程条目的名称，例如「周一工作日程」「考试当天安排」「节假日事项」", "A name for this schedule, for example Monday workday, exam day or holiday notes"],
        ["enabled", "启用", "Enabled", "是否启用该日程", "Whether this schedule is enabled"],
        ["priority", "优先级", "Priority", "日程条目通常用于当天的重要背景信息，一般不用设太大", "Schedules carry the important background of the day, so they rarely need a large priority"],
        ["scope", "生效范围", "Scope", "限制条目在哪些对话中生效, 可填写会话ID、群组ID或用户ID, 填 admin 表示仅管理员可用, 留空表示不限制。相当于定义日程的参与者", "Restrict the entry to session, group or user IDs; admin means administrators only; empty means unrestricted. This defines the participants of the schedule"],
        ["cron", "日程注入时间", "Schedule time", "使用 Cron 表达式（分 时 日 月 周）。到达指定时间点时，该日程获得一次激活资格", "A five-field cron expression (minute hour day month weekday). At each time point the schedule gets one activation"],
        ["holiday_filter", "节假日过滤", "Holiday filter", "在每天注入日程前先判断今天是不是法定工作日（自动识别法定节假日与调休）。不限：不判断；仅工作日：周末和法定节假日不注入（调休补班的周末照常注入）；仅节假日：只在周末和法定节假日注入（调休补班的周末不注入）", "Checks whether today is a statutory workday before injecting (holidays and make-up workdays included). Any: no check; Workdays only: skip weekends and holidays; Holidays only: inject only on weekends and holidays"],
        ["content", "当天日程内容", "Schedule content", "描述今天需要记住的事项、安排或规则。例如：今天是工作日、今天有会议、今天是节假日等。", "What the model should remember today: notes, plans or rules, for example a workday, a meeting or a holiday"]
      ]
    },
    {
      id: "group",
      label: { zh: "群聊条目", en: "Group entry" },
      hint: { zh: "对指定群聊生效", en: "Applies to one group" },
      fields: [
        ["name", "名称（群名）", "Name (group)", "条目的唯一标识, 用于管理和识别通常填写该群聊的名称或代称", "Unique entry name; usually the group name or a nickname for it"],
        ["enabled", "启用", "Enabled", "总开关关闭后该群聊条目将完全不参与激活判断", "When off the group entry takes no part in activation"],
        ["scope", "群聊限定（群聊ID）", "Group scope (group ID)", "必填！ 填写该群聊的群号, 用于确保只有该群聊中的消息才会触发此条目", "Required. The group number, so only messages from this group trigger the entry"],
        ["content", "提示词（群聊信息）", "Prompt (group info)", "用于描述该群聊的主题、氛围、规则或背景信息, 让模型理解当前所在的群聊环境", "Describe the theme, atmosphere, rules or background of the group so the model understands where it is"]
      ]
    },
    {
      id: "user",
      label: { zh: "用户条目", en: "User entry" },
      hint: { zh: "对指定用户生效", en: "Applies to one user" },
      fields: [
        ["name", "名称（用户名）", "Name (user)", "条目的唯一标识, 用于管理和识别通常填写该用户的昵称或代称即可", "Unique entry name; a nickname or alias of the user is enough"],
        ["enabled", "启用", "Enabled", "总开关关闭后该用户条目将完全不参与激活判断", "When off the user entry takes no part in activation"],
        ["scope", "用户限定（用户ID）", "User scope (user ID)", "必填！ 填写该用户的唯一 ID（如 QQ 号）, 用于确保只有该用户的消息才会触发此条目", "Required. The unique user ID (for example a QQ number), so only this user triggers the entry"],
        ["content", "提示词（用户信息）", "Prompt (user info)", "用于描述该用户的背景、性格、偏好或与他人的关系, 让模型清楚当前对话对象是谁", "Describe the background, personality, preferences or relationships of the user so the model knows who it talks to"]
      ]
    }
  ];

  var byId = {};
  TEMPLATES.forEach(function (template) { byId[template.id] = template; });

  function defaults(id) {
    var base = DEFAULTS[id] || DEFAULTS.default;
    var copy = {};
    Object.keys(base).forEach(function (key) {
      var value = base[key];
      copy[key] = Array.isArray(value) ? value.slice() : value;
    });
    return copy;
  }

  function templateHint(id) {
    var template = byId[id];
    return template ? template.hint : { zh: "", en: "" };
  }

  function fieldList(id) {
    var template = byId[id];
    return (template ? template.fields : byId.default.fields).map(function (row) {
      var meta = FIELD_META[id + "." + row[0]] || FIELD_META[row[0]] || { type: "text" };
      return {
        key: row[0],
        type: meta.type,
        slider: meta.slider || null,
        unit: meta.unit || null,
        options: meta.options || null,
        placeholder: meta.placeholder || "",
        label: { zh: row[1], en: row[2] },
        hint: { zh: row[3], en: row[4] }
      };
    });
  }

  window.WB_FORMS = {
    order: TEMPLATES.map(function (template) { return template.id; }),
    templates: TEMPLATES,
    defaults: defaults,
    fieldList: fieldList,
    templateHint: templateHint
  };
}());
