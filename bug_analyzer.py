#!/usr/bin/env python3
"""
Bug analyzer for main.py - checks for logical errors and issues
"""
import re
import ast

def analyze_file(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
        lines = content.split('\n')
    
    bugs = []
    
    # Check 1: Find incomplete return statements (lines that return without tuple when they should)
    for i, line in enumerate(lines, 1):
        if '_get_reconnect_delay' in ''.join(lines[max(0, i-10):i]):
            if 'return' in line and 'delay' in line:
                # Should always return (float, str) tuple
                if 'return delay' in line and ',' not in line and 'return delay,' not in line:
                    # Check if it has the second part
                    if line.strip() == 'return' or 'return delay' in line and not ', ' in line:
                        bugs.append({
                            'line': i,
                            'type': 'INCOMPLETE_RETURN',
                            'code': line.strip(),
                            'msg': f"Line {i}: Return statement appears incomplete - should return (float, str) tuple"
                        })
    
    # Check 2: Find lines with "except Exception:" followed by empty/incomplete handlers
    in_except = False
    except_start = 0
    for i, line in enumerate(lines, 1):
        if re.match(r'\s*except Exception.*?:', line):
            in_except = True
            except_start = i
            # Check next line
            if i < len(lines):
                next_line = lines[i].strip()
                if not next_line or next_line.startswith('#'):
                    # Could be OK if there's pass or something after
                    if i + 1 < len(lines):
                        next_next = lines[i + 1].strip()
                        if not next_next or next_next.startswith('def ') or next_next.startswith('class '):
                            bugs.append({
                                'line': i,
                                'type': 'EMPTY_EXCEPT',
                                'code': line.strip(),
                                'msg': f"Line {i}: Empty or incomplete except block"
                            })
    
    # Check 3: Look for inconsistent function signatures
    func_defs = {}
    for i, line in enumerate(lines, 1):
        if line.startswith('def '):
            match = re.match(r'def (\w+)\((.*?)\)\s*->\s*([\w\[\], |]+)?:', line)
            if match:
                name, params, rtype = match.groups()
                if name in func_defs:
                    # Check if return type is inconsistent
                    old_rtype = func_defs[name].get('rtype')
                    if old_rtype and old_rtype != (rtype or ''):
                        bugs.append({
                            'line': i,
                            'type': 'INCONSISTENT_RETURN',
                            'msg': f"Function {name} has inconsistent return types"
                        })
                else:
                    func_defs[name] = {'line': i, 'rtype': rtype}
    
    # Check 4: Verify all imports are used or at least available
    imports = {}
    for i, line in enumerate(lines, 1):
        if line.startswith('from ') or line.startswith('import '):
            imports[line.strip()] = i
    
    # Check 5: Look for missing json.load assignments
    for i, line in enumerate(lines, 1):
        if 'with open' in line and i + 1 < len(lines):
            # Check if next meaningful line has json.load
            j = i
            while j < min(i + 3, len(lines)):
                if 'json.load' in lines[j] and '=' not in lines[j]:
                    bugs.append({
                        'line': j + 1,
                        'type': 'MISSING_ASSIGNMENT',
                        'code': lines[j].strip(),
                        'msg': f"Line {j + 1}: json.load() result not assigned to variable"
                    })
                    break
                j += 1
    
    # Check 6: Find try-except blocks that might swallow important errors
    for i, line in enumerate(lines, 1):
        if 'except Exception' in line:
            # Check if there's a pass, return, or continue
            if i < len(lines):
                next_line = lines[i].strip()
                if next_line in ['pass', 'continue'] or next_line.startswith('return'):
                    # Check what was before
                    for j in range(max(0, i - 3), i):
                        if 'json.load' in lines[j] or 'json.dump' in lines[j]:
                            # This is likely a silent file operation error
                            # Check if data is used after without initialization
                            for k in range(i + 1, min(i + 5, len(lines))):
                                if 'data.' in lines[k] or 'data[' in lines[k]:
                                    bugs.append({
                                        'line': k + 1,
                                        'type': 'POTENTIAL_UNINITIALIZED',
                                        'code': lines[k].strip(),
                                        'msg': f"Line {k + 1}: Variable 'data' might be uninitialized (exception on line {i})"
                                    })
                                    break
                            break
    
    return bugs

if __name__ == '__main__':
    filepath = r'e:\NALA 2.1\Mark-XXXIX-main\main.py'
    bugs = analyze_file(filepath)
    
    print(f"Found {len(bugs)} potential bugs:\n")
    for bug in bugs:
        print(f"[{bug['type']}] Line {bug.get('line', '?')}")
        print(f"  {bug['msg']}")
        if 'code' in bug:
            print(f"  Code: {bug['code']}")
        print()
