(() => {
    const chatMessages = document.getElementById("chatMessages");
    const chatForm = document.getElementById("chatForm");
    const chatInput = document.getElementById("chatInput");
    const btnSend = document.getElementById("btnSend");
    const modeSelect = document.getElementById("modeSelect");
    const engineBadge = document.getElementById("engineBadge");
    const sessionTag = document.getElementById("sessionTag");

    const assignmentsList = document.getElementById("assignmentsList");
    const tasksList = document.getElementById("tasksList");
    const assignCount = document.getElementById("assignCount");
    const taskCount = document.getElementById("taskCount");
    const toolLogsList = document.getElementById("toolLogsList");

    const pendingBox = document.getElementById("pendingBox");
    const pendingList = document.getElementById("pendingList");
    const btnConfirmWrite = document.getElementById("btnConfirmWrite");
    const btnRejectWrite = document.getElementById("btnRejectWrite");
    const btnNewSession = document.getElementById("btnNewSession");
    const btnResetDb = document.getElementById("btnResetDb");

    function escapeHtml(str) {
        return String(str ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function renderMarkdownLite(text) {
        const lines = String(text ?? "").split("\n");
        const out = [];
        let i = 0;

        const fmtInline = (s) => {
            let r = escapeHtml(s);
            r = r.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
            r = r.replace(/`([^`]+)`/g, "<code>$1</code>");
            return r;
        };

        while (i < lines.length) {
            const line = lines[i];
            // Markdown 表格块
            if (line.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|[-:\s|]+\|\s*$/.test(lines[i + 1])) {
                const headers = line.trim().slice(1, -1).split("|").map(c => c.trim());
                i += 2;
                const rows = [];
                while (i < lines.length && lines[i].trim().startsWith("|")) {
                    const cells = lines[i].trim().slice(1, -1).split("|").map(c => c.trim());
                    rows.push(cells);
                    i++;
                }
                let tbl = '<table class="md-table"><thead><tr>' +
                    headers.map(h => `<th>${fmtInline(h)}</th>`).join("") +
                    "</tr></thead><tbody>" +
                    rows.map(r => "<tr>" + r.map(c => `<td>${fmtInline(c)}</td>`).join("") + "</tr>").join("") +
                    "</tbody></table>";
                out.push(tbl);
                continue;
            }
            if (/^#{1,4}\s+/.test(line)) {
                const title = line.replace(/^#{1,4}\s+/, "");
                out.push(`<div class="md-heading">${fmtInline(title)}</div>`);
            } else if (/^>\s?/.test(line)) {
                out.push(`<blockquote>${fmtInline(line.replace(/^>\s?/, ""))}</blockquote>`);
            } else if (/^---+$/.test(line.trim())) {
                out.push('<hr class="md-hr">');
            } else {
                out.push(fmtInline(line) + "<br>");
            }
            i++;
        }
        return out.join("");
    }

    function renderAssignments(list) {
        assignCount.textContent = list.length;
        if (!list.length) {
            assignmentsList.innerHTML = '<div class="data-meta">暂无课程作业记录</div>';
            return;
        }
        assignmentsList.innerHTML = list.map(a => `
            <div class="data-card">
                <div class="data-card-top">
                    <span class="tag tag-course">${escapeHtml(a.course)}</span>
                    <span class="tag ${a.status === '已提交' ? 'tag-done' : 'tag-todo'}">${escapeHtml(a.status)}</span>
                </div>
                <div class="data-title">#${a.id} ${escapeHtml(a.title)}</div>
                <div class="data-meta">截止：<strong>${escapeHtml(a.due_at)}</strong> | 预估：${a.estimated_hours}h</div>
            </div>
        `).join("");
    }

    function renderTasks(list) {
        taskCount.textContent = list.length;
        if (!list.length) {
            tasksList.innerHTML = '<div class="data-meta">暂无待办任务</div>';
            return;
        }
        tasksList.innerHTML = list.map(t => {
            const prioClass = t.priority === "高" ? "tag-high" : (t.priority === "中" ? "tag-mid" : "tag-low");
            const stClass = t.status === "已完成" ? "tag-done" : "tag-todo";
            return `
                <div class="data-card">
                    <div class="data-card-top">
                        <span class="tag tag-course">${escapeHtml(t.course)}</span>
                        <div>
                            <span class="tag ${prioClass}">${escapeHtml(t.priority)}</span>
                            <span class="tag ${stClass}">${escapeHtml(t.status)}</span>
                        </div>
                    </div>
                    <div class="data-title">#${t.id} ${escapeHtml(t.title)}</div>
                    <div class="data-meta">截止：<strong>${escapeHtml(t.due_at)}</strong></div>
                </div>
            `;
        }).join("");
    }

    function renderToolLogs(logs) {
        if (!logs || !logs.length) {
            toolLogsList.innerHTML = '<div class="data-meta">暂无工具调用记录，发送消息后将实时显示。</div>';
            return;
        }
        toolLogsList.innerHTML = logs.map(log => `
            <div class="log-item">
                <div class="log-top">
                    <span class="log-tool">${escapeHtml(log.tool_name)}()</span>
                    <span class="log-status st-${escapeHtml(log.status)}">${escapeHtml(log.status)}</span>
                </div>
                <div class="log-time">${escapeHtml(log.created_at)} · ${log.duration_ms} ms</div>
                <details>
                    <summary>查看输入 / 输出 JSON</summary>
                    <pre>Args: ${escapeHtml(JSON.stringify(log.arguments, null, 2))}\n\nResult: ${escapeHtml(JSON.stringify(log.result, null, 2))}</pre>
                </details>
            </div>
        `).join("");
    }

    function renderPending(pendingActions) {
        if (!pendingActions || !pendingActions.length) {
            pendingBox.classList.add("hidden");
            pendingList.innerHTML = "";
            return;
        }
        pendingBox.classList.remove("hidden");
        pendingList.innerHTML = pendingActions.map((p, i) => `
            <div>${i + 1}. <strong>[${escapeHtml(p.task.course)}]</strong> ${escapeHtml(p.task.title)}（截止：<code>${escapeHtml(p.task.due_at)}</code>，优先级：${escapeHtml(p.task.priority)}）</div>
        `).join("");
    }

    function appendMessage(role, text, metaInfo = null, toolTrace = null) {
        const div = document.createElement("div");
        div.className = `msg msg-${role}`;
        let metaHtml = role === "user" ? "🧑 我" : "🤖 StudyAgent";
        if (metaInfo) {
            metaHtml += ` · <span class="tag tag-mid">${escapeHtml(metaInfo)}</span>`;
        }
        let traceHtml = "";
        if (toolTrace && toolTrace.length) {
            traceHtml = `<div class="trace-pills">` + toolTrace.map(t => {
                const st = t.result && t.result.requires_confirmation ? "待确认" : (t.result && t.result.ok ? "OK" : "ERR/拦截");
                return `<span class="trace-pill">🔧 ${escapeHtml(t.tool_name)} [${st}]</span>`;
            }).join("") + `</div>`;
        }
        div.innerHTML = `
            <div class="msg-meta">${metaHtml}</div>
            <div class="msg-body">${renderMarkdownLite(text)}</div>
            ${traceHtml}
        `;
        chatMessages.appendChild(div);
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    async function refreshState() {
        const resp = await fetch("/api/state");
        const data = await resp.json();
        if (data.ok) {
            sessionTag.textContent = `Session: ${data.session_id}`;
            engineBadge.textContent = data.engine.label;
            renderAssignments(data.assignments);
            renderTasks(data.tasks);
            renderToolLogs(data.tool_logs);
            renderPending(data.pending_actions);
        }
    }

    async function sendChat(text) {
        if (!text.trim()) return;
        appendMessage("user", text);
        chatInput.value = "";
        btnSend.disabled = true;
        btnSend.textContent = "思考中...";

        try {
            const resp = await fetch("/api/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ message: text, mode: modeSelect.value })
            });
            const data = await resp.json();
            if (data.ok) {
                engineBadge.textContent = data.engine.label;
                appendMessage("assistant", data.reply, data.status, data.tool_trace);
                renderAssignments(data.assignments);
                renderTasks(data.tasks);
                renderToolLogs(data.tool_logs);
                renderPending(data.pending_actions);
            } else {
                appendMessage("assistant", `请求错误：${data.error}`, "ERROR");
            }
        } catch (err) {
            appendMessage("assistant", `网络请求异常：${err.message}`, "ERROR");
        } finally {
            btnSend.disabled = false;
            btnSend.textContent = "发送";
            chatInput.focus();
        }
    }

    async function sendConfirm(decision) {
        btnConfirmWrite.disabled = true;
        btnRejectWrite.disabled = true;
        appendMessage("user", decision === "confirm" ? "确认写入以上待办" : "拒绝创建，取消写入");
        try {
            const resp = await fetch("/api/confirm", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ decision, mode: modeSelect.value })
            });
            const data = await resp.json();
            if (data.ok) {
                appendMessage("assistant", data.reply, data.status, data.tool_trace);
                renderAssignments(data.assignments);
                renderTasks(data.tasks);
                renderToolLogs(data.tool_logs);
                renderPending(data.pending_actions);
            }
        } finally {
            btnConfirmWrite.disabled = false;
            btnRejectWrite.disabled = false;
        }
    }

    chatForm.addEventListener("submit", e => {
        e.preventDefault();
        sendChat(chatInput.value);
    });

    btnConfirmWrite.addEventListener("click", () => sendConfirm("confirm"));
    btnRejectWrite.addEventListener("click", () => sendConfirm("reject"));

    document.querySelectorAll(".tab-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
            document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));
            btn.classList.add("active");
            document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
        });
    });

    document.querySelectorAll(".chip").forEach(chip => {
        chip.addEventListener("click", () => {
            chatInput.value = chip.dataset.prompt;
            chatInput.focus();
        });
    });

    btnNewSession.addEventListener("click", async () => {
        await fetch("/api/session/new", { method: "POST" });
        chatMessages.innerHTML = "";
        appendMessage("assistant", "已开启新对话会话，上下文已清空。", "NEW_SESSION");
        await refreshState();
    });

    btnResetDb.addEventListener("click", async () => {
        if (!confirm("确认将数据库重置为实验指导书附录 C.1 的标准测试样本吗？")) return;
        const resp = await fetch("/api/reset", { method: "POST" });
        const data = await resp.json();
        if (data.ok) {
            chatMessages.innerHTML = "";
            appendMessage("assistant", "数据库已成功重置为附录 C.1 标准测试样本，并开启了新会话。", "RESET");
            renderAssignments(data.assignments);
            renderTasks(data.tasks);
            renderToolLogs(data.tool_logs);
            renderPending([]);
            sessionTag.textContent = `Session: ${data.session_id}`;
        }
    });

    refreshState();
})();
