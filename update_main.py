import os

with open('main.py', 'r', encoding='utf-8') as f:
    content = f.read()

mc_start = content.find('class ModelConfigService:')
main_start = content.find('def main():')

if mc_start != -1 and main_start != -1:
    main_code = content[:mc_start]
    main_code += '''# Export main file path for tq initialization
TQ_INIT_PATH = __file__

'''
    main_code += content[main_start:]
    
    with open('main.py', 'w', encoding='utf-8') as f:
        f.write(main_code)
    print('Updated main.py successfully')
else:
    print('Could not find markers in main.py')
