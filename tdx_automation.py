import time
import logging
from pywinauto import Desktop, Application
from pywinauto.keyboard import send_keys
import ctypes
from ctypes import wintypes

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ctypes 定义
user32 = ctypes.WinDLL('user32', use_last_error=True)
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

class INPUT(ctypes.Structure):
    class _INPUT(ctypes.Union):
        class _KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD),
                        ("wScan", wintypes.WORD),
                        ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD),
                        ("dwExtraInfo", ctypes.c_ulonglong)]
        _fields_ = [("ki", _KEYBDINPUT),
                    ("pad", ctypes.c_ubyte * 24)]
    _fields_ = [("type", wintypes.DWORD),
                ("u", _INPUT)]

def press_key_native(hexKeyCode):
    """按下按键"""
    x = INPUT(type=INPUT_KEYBOARD,
              u=INPUT._INPUT(ki=INPUT._INPUT._KEYBDINPUT(wVk=hexKeyCode)))
    user32.SendInput(1, ctypes.byref(x), ctypes.sizeof(x))

def release_key_native(hexKeyCode):
    """释放按键"""
    x = INPUT(type=INPUT_KEYBOARD,
              u=INPUT._INPUT(ki=INPUT._INPUT._KEYBDINPUT(wVk=hexKeyCode,
                                                         dwFlags=KEYEVENTF_KEYUP)))
    user32.SendInput(1, ctypes.byref(x), ctypes.sizeof(x))

def send_ctrl_f_native():
    """使用 SendInput 模拟 Ctrl+F"""
    VK_CONTROL = 0x11
    VK_F = 0x46
    
    press_key_native(VK_CONTROL)
    time.sleep(0.05)
    press_key_native(VK_F)
    time.sleep(0.05)
    release_key_native(VK_F)
    time.sleep(0.05)
    release_key_native(VK_CONTROL)
    time.sleep(0.1)

class TdxAutoWriter:
    def __init__(self):
        self.app = None
        self.main_window = None

    def connect(self):
        """连接到正在运行的通达信进程"""
        try:
            # 尝试连接通达信主程序 (TdxW.exe)
            # 注意：通达信进程名通常为 TdxW.exe，但也可能是其他变体
            # 这里尝试通过标题匹配连接
            self.app = Application(backend="win32").connect(path=r"TdxW.exe", timeout=3)
            # 获取主窗口 (通常包含 "通达信" 字样)
            windows = self.app.windows()
            for win in windows:
                title = win.window_text()
                if "通达信" in title:
                    self.main_window = win
                    logger.info(f"已连接到通达信窗口: {title}")
                    return True
            
            # 如果没找到，尝试通过类名查找 (通达信主窗口类名通常是 TdxW_MainFrame_Class)
            self.main_window = self.app.window(class_name="TdxW_MainFrame_Class")
            if self.main_window.exists():
                logger.info("通过类名连接到通达信主窗口")
                return True
                
            return False
        except Exception as e:
            logger.error(f"连接通达信失败: {e}")
            return False

    def activate_window(self):
        """激活通达信窗口"""
        if self.main_window:
            try:
                if self.main_window.is_minimized():
                    self.main_window.restore()
                self.main_window.set_focus()
                return True
            except Exception as e:
                logger.error(f"激活窗口失败: {e}")
        return False

    def write_formula(self, name, code, description=""):
        """
        尝试自动写入公式
        :param name: 公式名称
        :param code: 公式代码
        :param description: 公式描述
        """
        if not self.connect():
            return False, "未找到运行中的通达信软件，请先启动通达信。"

        if not self.activate_window():
            return False, "无法激活通达信窗口。"

        try:
            # 0. 清理环境：尝试关闭可能的干扰窗口（如“通达信信息”弹窗）
            # 通常这些弹窗也是 TdxW_MainFrame_Class 的子窗口或独立窗口
            # 尝试发送 ESC 键来关闭当前激活的弹出窗口
            logger.info("发送 ESC 清理干扰窗口")
            send_keys("{ESC}")
            time.sleep(0.5)
            send_keys("{ESC}")
            time.sleep(0.5)

            # 再次激活主窗口，确保焦点正确
            self.activate_window()

            # 1. 打开公式管理器 (Ctrl+F)
            # 先检查是否已经打开了
            manager_window = self.app.window(title="公式管理器")
            if not manager_window.exists():
                logger.info("尝试使用 pywinauto 发送 Ctrl+F")
                send_keys("^f")
                time.sleep(1)
            
            if not manager_window.exists():
                logger.info("尝试使用 ctypes 模拟 Ctrl+F (底层)")
                send_ctrl_f_native()
                time.sleep(1)

            # 再次检查
            if not manager_window.exists(timeout=2):
                # 尝试再次发送
                send_keys("^f")
                if not manager_window.exists(timeout=2):
                    # 如果还是没有，可能是焦点问题，或者已经被其他窗口遮挡
                    # 尝试通过菜单快捷键 Alt+F -> F (功能 -> 公式管理器) - 这取决于通达信版本，不一定通用
                    # 这里改为提示用户手动打开，并等待
                    logger.warning("自动打开公式管理器失败，等待用户手动打开...")
                    
                    # 尝试最后一种方式：Alt+F 激活菜单，然后按 F
                    send_keys("%f")
                    time.sleep(0.5)
                    send_keys("f")
                    time.sleep(1)

                    if not manager_window.exists():
                        # 不直接返回失败，而是给用户一个机会手动打开
                        # 这里可以是一个简单的循环等待，最多等待10秒
                        for i in range(10):
                            if manager_window.exists():
                                break
                            time.sleep(1)
                            if i == 0: # 只在第一次提示
                                # 这里返回一个特殊的错误码让UI层处理可能更好，但为了保持接口简单，我们直接等待
                                pass
                    
                    if not manager_window.exists():
                         return False, "无法自动打开公式管理器。请尝试手动打开“公式管理器”窗口后，再次点击“自动写入”。"

            # 确保公式管理器窗口处于激活状态
            try:
                if manager_window.is_minimized():
                    manager_window.restore()
                manager_window.set_focus()
            except:
                pass

            # 2. 查找并操作“公式管理器”窗口
            # (已在上面获取了 manager_window)
            
            # 尝试选中“技术指标公式”或“条件选股公式” -> “其他类型”
            try:
                tree_view = manager_window.child_window(class_name="SysTreeView32")
                if tree_view.exists():
                    # 尝试多种可能的路径组合
                    # 优先尝试技术指标公式，因为大多数写入操作是针对指标的
                    paths_to_try = [
                        ["技术指标公式", "其他类型"],
                        ["条件选股公式", "其他类型"],
                        ["条件选股公式", "其他"],
                        ["其他类型"],
                        ["技术指标公式"],
                        ["条件选股公式"]
                    ]
                    
                    found_node = False
                    for path in paths_to_try:
                        try:
                            # pywinauto treeview item 接受反斜杠分隔的路径字符串
                            path_str = "\\" + "\\".join(path)
                            item = tree_view.get_item(path_str)
                            item.click_input()
                            logger.info(f"已选中节点: {path_str}")
                            found_node = True
                            break
                        except Exception:
                            continue
                    
                    if not found_node:
                        logger.warning("未找到‘其他类型’节点，尝试直接点击新建")
            except Exception as e:
                logger.warning(f"操作树形菜单失败: {e}")

            # 3. 点击“新建”按钮
            # 通达信公式管理器中通常有“新建”按钮
            try:
                # 尝试点击“用户”或“技术指标公式”树节点 (这一步比较困难，通常默认选中用户公式)
                # 直接点击“新建”
                new_btn = manager_window.child_window(title="新建", control_type="Button")
                if new_btn.exists():
                    new_btn.click()
                else:
                    # 尝试用快捷键 Alt+N (如果支持) 或者通过坐标点击 (不可靠)
                    # 如果找不到新建按钮，提示用户
                    return False, "已打开公式管理器，但未找到“新建”按钮，请手动点击。"
            except Exception as e:
                logger.warning(f"点击新建按钮失败: {e}")
                return False, "点击新建按钮失败，请手动点击。"

            time.sleep(1)

            # 4. 在“指标公式编辑器”中输入内容
            editor_window = self.app.window(title="指标公式编辑器")
            if not editor_window.exists(timeout=3):
                return False, "无法打开指标公式编辑器。"

            # 填写公式名称
            # 假设第一个编辑框是名称，第二个是描述，大的编辑框是代码
            # 通达信编辑器通常有多个 Edit 控件
            edits = editor_window.children(class_name="Edit")
            
            # 简单的启发式规则：根据位置或顺序
            # 通常：名称(Top), 描述(Below Name), 代码(Bottom/Large)
            
            # 尝试通过控件ID或顺序写入
            # 这里采用一种尝试性的写入方法
            
            # 输入名称
            try:
                # 假设名称框是第一个或有特定标签
                # 通达信通常：公式名称(Edit1), 公式描述(Edit2), 密码(Edit3), 代码(Edit4)
                # 但不同版本可能不同。
                # 尝试直接设置文本
                if len(edits) >= 1:
                    edits[0].set_text(name) # 名称
                
                if len(edits) >= 2:
                    # 描述框通常是第二个
                    edits[1].set_text(description)

                # 代码框通常是最大的那个
                # 找到高度最大的 Edit 控件
                code_edit = None
                max_height = 0
                for edit in edits:
                    rect = edit.rectangle()
                    height = rect.bottom - rect.top
                    if height > max_height:
                        max_height = height
                        code_edit = edit
                
                if code_edit:
                    code_edit.set_text(code)
                else:
                    # 如果找不到，尝试通过剪贴板粘贴到当前焦点
                    # send_keys("^v") 
                    pass

            except Exception as e:
                logger.error(f"写入内容失败: {e}")
                return False, "写入公式内容失败。"

            # 5. 尝试点击“测试公式”或“确定”
            # test_btn = editor_window.child_window(title="测试公式", control_type="Button")
            # if test_btn.exists():
            #     test_btn.click()
            
            # 提示用户确认
            return True, "公式已自动填入，请检查并点击“确定”保存。"

        except Exception as e:
            logger.error(f"自动化过程出错: {e}")
            return False, f"自动化过程出错: {str(e)}"
