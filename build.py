import os
import subprocess
import sys
import shutil

def build():
    """执行项目打包流程。"""
    print("--- 开始打包流程 ---")
    
    # 1. 检查并安装必要依赖
    print("正在检查打包工具...")
    try:
        import PyInstaller
    except ImportError:
        print("未发现 PyInstaller, 正在安装...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])
    
    # 2. 清理旧的构建文件
    print("清理旧的构建文件 (build/, dist/)...")
    for folder in ['build', 'dist']:
        if os.path.exists(folder):
            shutil.rmtree(folder)
            
    # 3. 运行 PyInstaller
    spec_file = 'TDXFormulaApp.spec'
    if not os.path.exists(spec_file):
        print(f"错误: 未找到 {spec_file} 配置文件。")
        return

    print(f"正在使用 {spec_file} 进行打包...")
    try:
        # 使用 spec 文件打包
        subprocess.check_call(['pyinstaller', '--clean', spec_file])
        print("\n--- 打包成功！ ---")
        print(f"生成的可执行文件位于: {os.path.abspath('dist/TDXFormulaApp.exe')}")
    except subprocess.CalledProcessError as e:
        print(f"\n--- 打包失败: {e} ---")
    except Exception as e:
        print(f"\n--- 发生错误: {e} ---")

if __name__ == "__main__":
    build()
