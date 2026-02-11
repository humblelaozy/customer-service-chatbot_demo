#!/usr/bin/env python3
"""快速测试：对话 API（DeepSeek）+ 向量 API（Qwen）。"""
import asyncio
import sys
from pathlib import Path

# 保证项目根在 path 中
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


async def main():
    print("1. 加载配置（会读 .env）...")
    try:
        from config.model_config import load_model_config
        cfg = load_model_config()
        print("   配置加载成功。")
        # 仅做安全诊断：Key 是否存在及长度（不打印内容）
        import os
        dk = os.getenv("DEEPSEEK_API_KEY", "")
        ak = os.getenv("DASHSCOPE_API_KEY", "")
        print(f"   DEEPSEEK_API_KEY: {'已设置' if dk else '未设置'} (长度 {len(dk)})")
        print(f"   DASHSCOPE_API_KEY: {'已设置' if ak else '未设置'} (长度 {len(ak)})")
        if dk and (dk.startswith("sk-xxx") or len(dk) < 20):
            print("   提示: 请把 DEEPSEEK_API_KEY 换成平台真实密钥: https://platform.deepseek.com")
    except Exception as e:
        print(f"   配置失败: {e}")
        return 1

    print("\n2. 测试对话 API（DeepSeek）...")
    try:
        from config.model_api import chat_api
        reply = await chat_api([
            {"role": "user", "content": "只说一个字：好"},
        ])
        print(f"   回复: {reply[:80]}{'...' if len(reply) > 80 else ''}")
        print("   对话 API 正常。")
    except Exception as e:
        print(f"   对话 API 失败: {e}")
        return 2

    print("\n3. 测试向量 API（Qwen）...")
    try:
        from config.model_api import embed_text
        vec = embed_text("测试文本")
        print(f"   向量维度: {len(vec)}")
        print("   向量 API 正常。")
    except Exception as e:
        print(f"   向量 API 失败: {e}")
        return 3

    print("\n4. 测试 RAG 流水线（意图+检索+问答）...")
    try:
        from config.model_api import rag_reply
        result = await rag_reply("你好，请简单打个招呼", history=[])
        if result.success:
            if result.need_clarify:
                print(f"   澄清: {result.clarify_question[:60]}...")
            else:
                print(f"   回答: {result.answer[:80]}{'...' if len(result.answer) > 80 else ''}")
            print("   RAG 流水线正常。")
        else:
            print(f"   RAG 失败: {result.error}")
            return 4
    except Exception as e:
        print(f"   RAG 失败: {e}")
        return 4

    print("\n全部通过。")
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
