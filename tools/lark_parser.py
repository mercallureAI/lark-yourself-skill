#!/usr/bin/env python3
"""飞书聊天记录解析器

两个 action：
  fetch  — 调用 lark CLI 批量拉取消息，缓存到本地 JSON
  parse  — 读取缓存，分析"我"的消息特征

Usage:
    python lark_parser.py --action fetch --config lark-import.json --cache-dir /tmp/lark_out
    python lark_parser.py --action parse --config lark-import.json --cache-dir /tmp/lark_out --output /tmp/lark_analysis.txt
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

# 复用微信解析器的分析逻辑
sys.path.insert(0, str(Path(__file__).parent))
from wechat_parser import analyze_messages


def load_config(config_path: str) -> dict:
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def fetch(config: dict, cache_dir: str, chat_ids: list = None):
    """调用 lark CLI 拉取每个群聊的消息，支持断点续传和去重"""
    os.makedirs(cache_dir, exist_ok=True)
    date_from = config.get('date_from', '')
    date_to = config.get('date_to', '')

    import platform
    cli = 'lark-cli.cmd' if platform.system() == 'Windows' else 'lark-cli'

    chats = config['chats']
    if chat_ids:
        chats = [c for c in chats if c['id'] in chat_ids]

    for chat in chats:
        chat_id = chat['id']
        name = chat.get('name', chat_id)
        out_path = os.path.join(cache_dir, f"{chat_id}.json")
        ckpt_path = os.path.join(cache_dir, f"{chat_id}.ckpt")

        # 已完成（有缓存无 checkpoint）→ 跳过
        if os.path.exists(out_path) and not os.path.exists(ckpt_path):
            try:
                with open(out_path, 'r', encoding='utf-8') as f:
                    cached = json.load(f)
                print(f"跳过 {name}，已有 {cached.get('count', 0)} 条缓存", flush=True)
                continue
            except (json.JSONDecodeError, ValueError):
                print(f"缓存文件损坏，重新拉取 {name}...", flush=True)

        # 断点续传：加载已有缓存和 checkpoint
        all_messages = []
        seen_ids: set = set()
        page_token = None

        if os.path.exists(ckpt_path) and os.path.exists(out_path):
            try:
                with open(out_path, 'r', encoding='utf-8') as f:
                    cached = json.load(f)
                all_messages = cached.get('messages', [])
                seen_ids = {m.get('message_id') for m in all_messages if m.get('message_id')}
                with open(ckpt_path, 'r', encoding='utf-8') as f:
                    page_token = json.load(f).get('page_token')
                print(f"续传 {name}，已有 {len(all_messages)} 条，继续拉取...", flush=True)
            except (json.JSONDecodeError, ValueError):
                print(f"缓存损坏，重新拉取 {name}...", flush=True)
                all_messages, seen_ids, page_token = [], set(), None
        else:
            print(f"拉取 {name} ({chat_id})...", flush=True)

        cmd = [cli, 'im', '+chat-messages-list', '--chat-id', chat_id, '--page-size', '50']
        if date_from:
            cmd += ['--start', date_from]
        if date_to:
            cmd += ['--end', date_to]

        try:
            while True:
                page_cmd = cmd[:]
                if page_token:
                    page_cmd += ['--page-token', page_token]
                result = subprocess.run(page_cmd, capture_output=True, text=True, encoding='utf-8')
                if result.returncode != 0:
                    print(f"  警告：{name} 拉取失败 — {result.stderr.strip()}", file=sys.stderr)
                    break
                data = json.loads(result.stdout)
                inner = data.get('data', data)
                items = inner.get('messages', inner.get('items', []))

                # 去重
                new_items = [m for m in items if m.get('message_id') not in seen_ids]
                for m in new_items:
                    seen_ids.add(m.get('message_id'))
                all_messages.extend(new_items)

                page_token = inner.get('page_token')
                has_more = bool(page_token) and inner.get('has_more', False)

                # 每页写缓存，防止中断丢数据
                with open(out_path, 'w', encoding='utf-8') as f:
                    json.dump({'messages': all_messages, 'count': len(all_messages)}, f, ensure_ascii=False)
                print(f"  已拉取 {len(all_messages)} 条...", end='\r', flush=True)

                if not has_more:
                    if os.path.exists(ckpt_path):
                        os.remove(ckpt_path)
                    break

                # 保存 checkpoint 供下次续传
                with open(ckpt_path, 'w', encoding='utf-8') as f:
                    json.dump({'page_token': page_token}, f)

            print(f"\n  共 {len(all_messages)} 条，已缓存到 {out_path}")
        except FileNotFoundError:
            print("错误：找不到 lark-cli 命令，请确认已安装并在 PATH 中", file=sys.stderr)
            sys.exit(1)


def extract_text(msg: dict) -> str:
    """从飞书消息中提取纯文本内容"""
    if msg.get('msg_type') != 'text':
        return ''
    content = msg.get('content', '')
    # lark-cli 已将 content 解码为字符串，不是 JSON
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed.get('text', content)
            return content  # content 是纯字符串（如 "6"），json.loads 解析为 int/float
        except (json.JSONDecodeError, TypeError):
            return content
    return ''


def parse(config: dict, cache_dir: str, output_path: str):
    """读取缓存 JSON，过滤目标用户消息，输出分析报告"""
    target_id = config['target_open_id']
    messages = []

    for json_file in Path(cache_dir).glob('*.json'):
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            for msg in data.get('messages', []):
                text = extract_text(msg)
                if not text:
                    continue
                sender_id = msg.get('sender', {}).get('id', '')
                messages.append({
                    'sender': '我' if sender_id == target_id else 'other',
                    'content': text,
                    'timestamp': msg.get('create_time', ''),
                })
        except Exception as e:
            print(f"警告：读取 {json_file} 失败 — {e}", file=sys.stderr)

    if not messages:
        print("未找到任何文本消息", file=sys.stderr)
        sys.exit(1)

    result = analyze_messages(messages, '我')

    os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(f"# 飞书聊天记录分析\n\n")
        f.write(f"目标用户：{target_id}\n")
        f.write(f"总消息数：{result.get('total_messages', 'N/A')}\n")
        f.write(f"目标消息数：{result.get('target_messages', 'N/A')}\n\n")

        analysis = result.get('analysis', {})

        if analysis.get('top_particles'):
            f.write("## 高频语气词\n")
            for word, count in analysis['top_particles']:
                f.write(f"- {word}: {count}次\n")
            f.write("\n")

        if analysis.get('top_emojis'):
            f.write("## 高频 Emoji\n")
            for emoji, count in analysis['top_emojis']:
                f.write(f"- {emoji}: {count}次\n")
            f.write("\n")

        if analysis.get('punctuation_habits'):
            f.write("## 标点习惯\n")
            for punct, count in analysis['punctuation_habits'].items():
                f.write(f"- {punct}: {count}次\n")
            f.write("\n")

        f.write("## 消息风格\n")
        f.write(f"- 平均消息长度：{analysis.get('avg_message_length', 'N/A')} 字\n")
        f.write(f"- 风格：{'短句连发型' if analysis.get('message_style') == 'short_burst' else '长段落型'}\n\n")

        if result.get('sample_messages'):
            f.write("## 消息样本（前50条）\n")
            for i, msg in enumerate(result['sample_messages'], 1):
                f.write(f"{i}. {msg}\n")

    print(f"分析完成，结果已写入 {output_path}")


def main():
    parser = argparse.ArgumentParser(description='飞书聊天记录解析器')
    parser.add_argument('--action', required=True, choices=['fetch', 'parse'])
    parser.add_argument('--config', required=True, help='配置文件路径 (lark-import.json)')
    parser.add_argument('--cache-dir', required=True, help='消息缓存目录')
    parser.add_argument('--chat-ids', nargs='+', help='只拉取指定 chat_id（可多个，空格分隔）')
    parser.add_argument('--output', help='分析结果输出路径（parse 时必填）')
    args = parser.parse_args()

    config = load_config(args.config)

    if args.action == 'fetch':
        fetch(config, args.cache_dir, args.chat_ids)
    else:
        if not args.output:
            print("错误：parse 模式需要 --output 参数", file=sys.stderr)
            sys.exit(1)
        parse(config, args.cache_dir, args.output)


if __name__ == '__main__':
    main()
