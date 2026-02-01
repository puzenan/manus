document.addEventListener('DOMContentLoaded', () => {
    const chatHistory = document.getElementById('chatHistory');
    const messageInput = document.getElementById('messageInput');
    const sendButton = document.getElementById('sendButton');

    function createMessage(text, type) {
        const messageDiv = document.createElement('div');
        messageDiv.classList.add('message', type);
        
        const bubbleDiv = document.createElement('div');
        bubbleDiv.classList.add('bubble');
        bubbleDiv.textContent = text;
        
        messageDiv.appendChild(bubbleDiv);
        return messageDiv;
    }

    function createStatusMessage(text) {
        const messageDiv = document.createElement('div');
        messageDiv.classList.add('message', 'system', 'status-message');
        messageDiv.id = 'status-message';
        
        const bubbleDiv = document.createElement('div');
        bubbleDiv.classList.add('bubble', 'status-bubble');
        bubbleDiv.innerHTML = `<span class="spinner"></span> ${text}`;
        
        messageDiv.appendChild(bubbleDiv);
        return messageDiv;
    }

    function createTaskList(userIntent, tasks) {
        const messageDiv = document.createElement('div');
        messageDiv.classList.add('message', 'system', 'task-list-message');
        messageDiv.id = 'task-list-message';
        
        const bubbleDiv = document.createElement('div');
        bubbleDiv.classList.add('bubble', 'task-list-bubble');
        
        let html = `<div class="task-list-header">📋 任务规划</div>`;
        html += `<div class="task-intent">${userIntent}</div>`;
        html += `<ul class="task-list">`;
        
        for (const task of tasks) {
            html += `<li class="task-item" data-task-id="${task.id}">
                <span class="task-checkbox">⬜</span>
                <span class="task-text">${task.task}</span>
                <span class="task-type">${task.type}</span>
            </li>`;
        }
        
        html += `</ul>`;
        bubbleDiv.innerHTML = html;
        messageDiv.appendChild(bubbleDiv);
        return messageDiv;
    }

    function updateTaskStatus(taskId, status) {
        const taskItem = document.querySelector(`.task-item[data-task-id="${taskId}"]`);
        if (taskItem) {
            const checkbox = taskItem.querySelector('.task-checkbox');
            if (status === 'running') {
                checkbox.textContent = '🔄';
                taskItem.classList.add('running');
            } else if (status === 'done') {
                checkbox.textContent = '✅';
                taskItem.classList.remove('running');
                taskItem.classList.add('done');
            }
        }
    }

    function updateStatusMessage(text) {
        const statusMsg = document.getElementById('status-message');
        if (statusMsg) {
            const bubble = statusMsg.querySelector('.bubble');
            bubble.innerHTML = `<span class="spinner"></span> ${text}`;
        }
    }

    function removeStatusMessage() {
        const statusMsg = document.getElementById('status-message');
        if (statusMsg) statusMsg.remove();
    }

    async function sendMessage() {
        const text = messageInput.value.trim();
        if (!text) return;

        // Add user message
        const userMessage = createMessage(text, 'user');
        chatHistory.appendChild(userMessage);
        
        // Clear input
        messageInput.value = '';
        
        // Scroll to bottom
        chatHistory.scrollTop = chatHistory.scrollHeight;

        // Disable input while waiting
        sendButton.disabled = true;
        messageInput.disabled = true;

        // Show initial status
        const statusMessage = createStatusMessage('正在规划任务...');
        chatHistory.appendChild(statusMessage);
        chatHistory.scrollTop = chatHistory.scrollHeight;

        try {
            const response = await fetch('http://127.0.0.1:8000/chat', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({ message: text }),
            });

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                
                // Parse SSE events
                const lines = buffer.split('\n');
                buffer = lines.pop() || ''; // Keep incomplete line in buffer

                for (const line of lines) {
                    if (line.startsWith('event:')) {
                        // Store event type for next data line
                        window._currentEvent = line.substring(6).trim();
                    } else if (line.startsWith('data:')) {
                        const eventType = window._currentEvent || 'message';
                        const data = line.substring(5).trim();
                        
                        if (data) {
                            try {
                                const parsed = JSON.parse(data);
                                handleSSEEvent(eventType, parsed);
                            } catch (e) {
                                console.error('Failed to parse SSE data:', data, e);
                            }
                        }
                    }
                }
            }
        } catch (error) {
            console.error('Error:', error);
            removeStatusMessage();
            const errorMessage = createMessage('连接失败，请确保后端服务已启动。', 'system');
            chatHistory.appendChild(errorMessage);
        } finally {
            // Re-enable input
            sendButton.disabled = false;
            messageInput.disabled = false;
            messageInput.focus();
            chatHistory.scrollTop = chatHistory.scrollHeight;
        }
    }

    function handleSSEEvent(eventType, data) {
        console.log('SSE Event:', eventType, data);

        switch (eventType) {
            case 'status':
                updateStatusMessage(data.message);
                break;

            case 'tasks':
                removeStatusMessage();
                const taskList = createTaskList(data.user_intent, data.tasks);
                chatHistory.appendChild(taskList);
                chatHistory.scrollTop = chatHistory.scrollHeight;
                break;

            case 'task_start':
                updateTaskStatus(data.task_id, 'running');
                break;

            case 'task_done':
                updateTaskStatus(data.task_id, 'done');
                break;

            case 'done':
                const botMessage = createMessage(data.reply, 'system');
                chatHistory.appendChild(botMessage);
                chatHistory.scrollTop = chatHistory.scrollHeight;
                break;

            case 'error':
                removeStatusMessage();
                const errorMessage = createMessage(`错误: ${data.message}`, 'system');
                chatHistory.appendChild(errorMessage);
                break;
        }
    }

    sendButton.addEventListener('click', sendMessage);

    messageInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            sendMessage();
        }
    });
});