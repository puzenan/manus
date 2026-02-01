import os
import json
import asyncio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from openai import OpenAI
from dotenv import load_dotenv
from sse_starlette.sse import EventSourceResponse
from prompts import (
    get_planner_system_prompt, 
    get_planner_user_prompt,
    get_executor_system_prompt,
    get_executor_user_prompt,
    get_verifier_system_prompt,
    get_verifier_user_prompt
)
from tools import execute_tool, format_search_result

# 加载 .env 配置文件
load_dotenv()

app = FastAPI()

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 初始化 DeepSeek 客户端
client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com"
)

class ChatMessage(BaseModel):
    message: str


def call_planner(user_message: str) -> dict:
    """
    调用 Planner 智能体，将用户请求拆分为子任务
    """
    system_prompt = get_planner_system_prompt()
    user_prompt = get_planner_user_prompt(user_message)
    
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        response_format={"type": "json_object"}
    )
    
    planner_output = response.choices[0].message.content
    
    try:
        return json.loads(planner_output)
    except json.JSONDecodeError as e:
        return {"error": "Failed to parse planner output", "raw": planner_output}


def call_executor(sub_task: dict, context: str = "") -> dict:
    """
    调用 Executor 智能体，分析子任务并决定工具调用
    """
    system_prompt = get_executor_system_prompt()
    user_prompt = get_executor_user_prompt(sub_task, context)
    
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        response_format={"type": "json_object"}
    )
    
    executor_output = response.choices[0].message.content
    
    try:
        return json.loads(executor_output)
    except json.JSONDecodeError as e:
        return {"error": "Failed to parse executor output", "raw": executor_output}


def generate_final_response(user_message: str, plan: dict, task_results: list) -> tuple[str, str]:
    """
    使用 deepseek-reasoner 生成最终回复
    
    Returns:
        tuple: (draft_response, results_str) 初步回复和执行结果字符串
    """
    # 构建上下文
    results_str = ""
    for i, result in enumerate(task_results):
        results_str += f"\n--- 子任务 {i+1} 执行结果 ---\n{result}\n"
    
    context = f"""用户问题: {user_message}

任务规划:
- 用户意图: {plan.get('user_intent', 'N/A')}

各子任务执行结果:
{results_str}

请根据以上搜索结果和任务执行结果，给出完整、准确、有条理的回复。直接回答用户的问题，不要提及"根据搜索结果"等。"""

    # 打印模型汇总答案时的输入
    print(f"\n{'='*60}")
    print(f"[模型汇总输入]")
    print(f"{'='*60}")
    print(context)
    print(f"{'='*60}\n")

    response = client.chat.completions.create(
        model="deepseek-reasoner",
        messages=[
            {"role": "user", "content": context}
        ]
    )
    
    return response.choices[0].message.content, results_str


def call_verifier(user_message: str, executor_results: str, draft_response: str) -> str:
    """
    调用 Verifier 智能体，校验并优化最终回复
    
    Args:
        user_message: 用户原始问题
        executor_results: Executor 执行的结果
        draft_response: 初步生成的回复
    
    Returns:
        str: 优化后的回复
    """
    system_prompt = get_verifier_system_prompt()
    user_prompt = get_verifier_user_prompt(user_message, executor_results, draft_response)
    
    response = client.chat.completions.create(
        model="deepseek-chat",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        response_format={"type": "json_object"}
    )
    
    verifier_output = response.choices[0].message.content
    
    # 打印 Verifier 输出
    print(f"\n{'='*60}")
    print(f"[Verifier 输出]")
    print(f"{'='*60}")
    print(verifier_output)
    print(f"{'='*60}\n")
    
    try:
        result = json.loads(verifier_output)
        # 返回优化后的回复
        return result.get('optimized_response', draft_response)
    except json.JSONDecodeError:
        # 解析失败时返回原回复
        return draft_response


async def process_chat_stream(user_message: str):
    """
    处理聊天请求的流式生成器
    """
    try:
        # Step 1: 发送"规划中"状态
        yield {
            "event": "status",
            "data": json.dumps({"status": "planning", "message": "正在规划任务..."}, ensure_ascii=False)
        }
        await asyncio.sleep(0.1)
        
        # Step 2: 调用 Planner
        plan = call_planner(user_message)
        
        if "error" in plan:
            yield {
                "event": "error",
                "data": json.dumps({"message": f"任务规划失败"}, ensure_ascii=False)
            }
            return
        
        # Step 3: 发送任务列表到前端
        sub_tasks = plan.get('sub_tasks', [])
        yield {
            "event": "tasks",
            "data": json.dumps({
                "user_intent": plan.get('user_intent', ''),
                "tasks": [{"id": t['id'], "task": t['task'], "type": t['type'], "status": "pending"} for t in sub_tasks]
            }, ensure_ascii=False)
        }
        await asyncio.sleep(0.1)
        
        # Step 4: 逐个执行子任务
        task_results = []
        context = ""
        
        for sub_task in sub_tasks:
            task_id = sub_task['id']
            
            # 通知前端当前任务开始执行
            yield {
                "event": "task_start",
                "data": json.dumps({"task_id": task_id}, ensure_ascii=False)
            }
            await asyncio.sleep(0.1)
            
            # 调用 Executor 分析任务
            executor_result = call_executor(sub_task, context)
            
            # 执行任务
            if executor_result.get('need_tool'):
                tool_name = executor_result.get('tool_name')
                tool_params = executor_result.get('tool_params', {})
                
                # 调用工具
                tool_result = execute_tool(tool_name, tool_params)
                
                # 格式化结果用于上下文
                result = format_search_result(tool_result)
            else:
                result = executor_result.get('direct_response', '任务完成')
            
            task_results.append(result)
            context += f"\n子任务{task_id}结果:\n{result}\n"
            
            # 通知前端任务完成
            yield {
                "event": "task_done",
                "data": json.dumps({"task_id": task_id, "result": result[:200]}, ensure_ascii=False)
            }
            await asyncio.sleep(0.1)
        
        # Step 5: 生成初步回复
        yield {
            "event": "status",
            "data": json.dumps({"status": "generating", "message": "正在生成回复..."}, ensure_ascii=False)
        }
        await asyncio.sleep(0.1)
        
        draft_reply, executor_results_str = generate_final_response(user_message, plan, task_results)
        
        # Step 6: 调用 Verifier 校验和优化回复
        yield {
            "event": "status",
            "data": json.dumps({"status": "verifying", "message": "正在校验优化..."}, ensure_ascii=False)
        }
        await asyncio.sleep(0.1)
        
        final_reply = call_verifier(user_message, executor_results_str, draft_reply)
        
        # Step 7: 发送最终回复
        yield {
            "event": "done",
            "data": json.dumps({"reply": final_reply}, ensure_ascii=False)
        }
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        yield {
            "event": "error",
            "data": json.dumps({"message": f"处理失败: {str(e)}"}, ensure_ascii=False)
        }


@app.post("/chat")
async def chat(chat_message: ChatMessage):
    """
    SSE 端点，流式返回任务执行进度
    """
    return EventSourceResponse(process_chat_stream(chat_message.message))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)