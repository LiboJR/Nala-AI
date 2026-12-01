#!/usr/bin/env python3
"""
Comprehensive bug finder - looks for actual runtime and logic issues
"""
import re

def find_bugs():
    with open(r'e:\NALA 2.1\Mark-XXXIX-main\main.py', 'r', encoding='utf-8') as f:
        content = f.read()
        lines = content.split('\n')
    
    bugs = []
    
    # Bug 1: Check if _get_api_key function is correct
    # Lines 166-175 should be checked
    for i in range(165, 176):
        if i < len(lines):
            print(f"Line {i+1}: {lines[i]}")
    
    print("\n" + "="*80 + "\n")
    
    # Bug 2: Check _get_reconnect_delay function (should return tuple)
    found_reconnect = False
    for i, line in enumerate(lines):
        if '_get_reconnect_delay' in line and 'def' in line:
            found_reconnect = True
            start_line = i
            print(f"Found _get_reconnect_delay at line {i+1}")
            for j in range(i, min(i+30, len(lines))):
                print(f"Line {j+1}: {lines[j]}")
            print("\n" + "="*80 + "\n")
            break
    
    # Bug 3: Look for all except blocks without handlers
    print("Checking except blocks...\n")
    for i, line in enumerate(lines):
        if 'except Exception' in line:
            # Get context
            if i < len(lines) - 1:
                next_line = lines[i+1]
                if not next_line.strip() or next_line.strip().startswith('#'):
                    # Check what follows
                    found_handler = False
                    for j in range(i+1, min(i+5, len(lines))):
                        if lines[j].strip() and not lines[j].strip().startswith('#'):
                            if lines[j].strip() not in ['pass', 'continue', 'break']:
                                if 'return' not in lines[j] and 'raise' not in lines[j]:
                                    # Check indentation
                                    indent = len(lines[j]) - len(lines[j].lstrip())
                                    except_indent = len(line) - len(line.lstrip())
                                    if indent > except_indent:
                                        found_handler = True
                                        break
                            break
                    
                    if not found_handler:
                        print(f"Line {i+1}: except block may lack proper handler")
                        print(f"  {line}")
                        print(f"  {lines[i+1] if i+1 < len(lines) else 'EOF'}")
                        print()

if __name__ == '__main__':
    find_bugs()
