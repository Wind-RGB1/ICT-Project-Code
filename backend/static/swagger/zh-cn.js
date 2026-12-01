/* Swagger UI 界面汉化（自托管，不依赖 CDN）
 *
 * 背景：FastAPI 的 /docs 由 Swagger UI 渲染，界面按钮和表头是英文；
 *       评委看中文更顺。这里用 MutationObserver 把常用标签替换成中文，
 *       只替换纯文本节点，跳过 <pre>/<code>/<textarea>，不会破坏 JSON 示例。
 *
 * 用法：由 /docs 页面在 </body> 前引入。
 */
(function () {
  "use strict";

  var DICT = {
    // 操作按钮
    "Try it out": "在线调试",
    "Cancel": "取消",
    "Execute": "发送请求",
    "Clear": "清空",
    "Authorize": "授权",
    "Close": "关闭",
    "Download": "下载",
    "Copy to clipboard": "复制",
    "Copied": "已复制",
    "Expand all": "全部展开",
    "Collapse all": "全部收起",
    // 区块标题
    "Parameters": "请求参数",
    "No parameters": "无参数",
    "Request body": "请求体",
    "Request headers": "请求头",
    "Response headers": "响应头",
    "Responses": "响应",
    "Response body": "响应内容",
    "Server response": "服务器响应",
    "Models": "数据模型",
    "Schema": "数据结构",
    "Example Value": "示例值",
    "Media type": "内容类型",
    "Request URL": "请求地址",
    "Details": "详情",
    "Code": "状态码",
    "Links": "关联",
    "No links": "无关联",
    "Required": "必填",
    "Description": "说明",
    "Name": "名称",
    "Default value": "默认值",
    "Loading...": "加载中…",
    "Failed to fetch.": "请求失败。",
    "Undocumented": "未记录"
  };

  var SKIP_SELECTOR = "pre, code, textarea, .microlight, .highlight-code";

  function translateNode(node) {
    var text = node.nodeValue;
    if (!text) return;
    var trimmed = text.trim();
    if (!trimmed) return;
    var zh = DICT[trimmed];
    if (zh && trimmed !== zh) {
      node.nodeValue = text.replace(trimmed, zh);
    }
  }

  function translateTree(root) {
    if (!root) return;
    if (root.nodeType === 3) {
      if (root.parentElement && root.parentElement.closest && root.parentElement.closest(SKIP_SELECTOR)) return;
      translateNode(root);
      return;
    }
    if (root.nodeType !== 1) return;
    if (root.closest && root.closest(SKIP_SELECTOR)) return;

    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var node;
    while ((node = walker.nextNode())) {
      translateNode(node);
    }
  }

  function start() {
    translateTree(document.body);
    var observer = new MutationObserver(function (mutations) {
      for (var i = 0; i < mutations.length; i++) {
        var m = mutations[i];
        if (m.type === "characterData") {
          translateTree(m.target);
        }
        for (var j = 0; j < m.addedNodes.length; j++) {
          translateTree(m.addedNodes[j]);
        }
      }
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
