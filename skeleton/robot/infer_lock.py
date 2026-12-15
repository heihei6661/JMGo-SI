# -*- coding: utf-8 -*-
"""infer_lock.py —— 串行化所有本地模型推理（ASR/TTS/检测共用）。

onnxruntime 的 int8 模型在并发调用时偶发
「GetElementType is not implemented」并返回空结果；
麦克风常开 + 边听边说时最容易撞上。一个全局锁解决。
"""
import threading

LOCK = threading.RLock()
