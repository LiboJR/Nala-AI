#!/usr/bin/env python3
"""
Advanced bug detector - finds logical, performance, and code quality issues
"""
import re
import ast
from collections import defaultdict

def analyze():
    with open(r'e:\NALA 2.1\Mark-XXXIX-main\main.py', 'r', encoding='utf-8') as f:
        lines = f.readlines()
        content = ''.join(lines)
    
    issues = []
    
    # Issue 1: Find except blocks that catch Exception too broadly
    for i, line in enumerate(lines):
        if 'except Exception' in line and 'as' not in line:
            # This is catching Exception without assigning to a variable
            # Check if it's actually handling the error
            if i + 1 < len(lines):
                next_line = lines[i+1].strip()
                if next_line in ['pass', 'return ""', 'return', 'return None', 'return {}', 'return []']:
                    # This is silently swallowing errors
                    issues.append({
                        'line': i + 1,
                        'severity': 'MEDIUM',
                        'type': 'SILENT_ERROR',
                        'msg': f"Line {i+1}: Silently swallowing exceptions with 'except Exception: {next_line}'",
                        'code': lines[i].rstrip() + ' ' + next_line
                    })
    
    # Issue 2: Undefined variables after exception handlers
    for i, line in enumerate(lines):
        if 'except Exception' in line:
            # Look back to see what variable was being set
            var_name = None
            for j in range(i-1, max(0, i-5), -1):
                match = re.match(r'\s*(\w+)\s*=', lines[j])
                if match:
                    var_name = match.group(1)
                    break
            
            if var_name:
                # Check if this variable is used after the except block
                # without a guarantee it's initialized
                indent_level = len(line) - len(line.lstrip())
                for j in range(i+2, min(i+10, len(lines))):
                    if lines[j].strip() and not lines[j].strip().startswith('#'):
                        curr_indent = len(lines[j]) - len(lines[j].lstrip())
                        if curr_indent <= indent_level:
                            # Back to parent level
                            break
                        if curr_indent > indent_level:
                            if var_name in lines[j] and 'return' not in lines[i+1]:
                                issues.append({
                                    'line': j + 1,
                                    'severity': 'HIGH',
                                    'type': 'POTENTIAL_UNINITIALIZED',
                                    'msg': f"Line {j+1}: Variable '{var_name}' may be uninitialized if exception occurs",
                                    'code': lines[j].strip()
                                })
                            break
    
    # Issue 3: Missing return statements in async functions
    for i, line in enumerate(lines):
        if 'async def' in line:
            if '->' in line:
                return_type = re.search(r'->\s*(\w+)', line)
                if return_type and return_type.group(1) != 'None':
                    # Should have a return
                    func_indent = len(line) - len(line.lstrip())
                    has_return = False
                    
                    for j in range(i+1, min(i+100, len(lines))):
                        curr_indent = len(lines[j]) - len(lines[j].lstrip())
                        if lines[j].strip() and curr_indent <= func_indent and j > i:
                            break
                        if 'return' in lines[j]:
                            has_return = True
                            break
                    
                    if not has_return:
                        func_name = re.search(r'def\s+(\w+)', line).group(1)
                        issues.append({
                            'line': i + 1,
                            'severity': 'MEDIUM',
                            'type': 'MISSING_RETURN',
                            'msg': f"Line {i+1}: Async function '{func_name}' declares return type but doesn't return",
                            'code': line.strip()
                        })
    
    # Issue 4: Incorrect tuple returns
    for i, line in enumerate(lines):
        if 'def _get_reconnect_delay' in line:
            # Check all return statements
            func_indent = len(line) - len(line.lstrip())
            for j in range(i+1, min(i+50, len(lines))):
                curr_indent = len(lines[j]) - len(lines[j].lstrip())
                if lines[j].strip() and curr_indent <= func_indent and 'def' in lines[j]:
                    break
                if 'return' in lines[j]:
                    # Should return a tuple (float, str)
                    if 'return' in lines[j].strip() and ',' not in lines[j]:
                        if 'return delay' in lines[j] and 'type(exc)' not in lines[j]:
                            # Looks like incomplete tuple
                            issues.append({
                                'line': j + 1,
                                'severity': 'HIGH',
                                'type': 'INCOMPLETE_RETURN',
                                'msg': f"Line {j+1}: Return statement may be incomplete for tuple return",
                                'code': lines[j].strip()
                            })
    
    # Issue 5: Check for hardcoded credentials or API keys
    for i, line in enumerate(lines):
        if re.search(r'(password|api_key|secret|token)\s*=\s*["\'](?!.*placeholder|.*changeme)[^"\']{10,}', line, re.I):
            issues.append({
                'line': i + 1,
                'severity': 'CRITICAL',
                'type': 'HARDCODED_SECRET',
                'msg': f"Line {i+1}: Potential hardcoded API key or secret",
                'code': line.strip()[:60] + "..."
            })
    
    # Issue 6: Check for except blocks that don't handle specific exceptions
    bare_except_count = 0
    for i, line in enumerate(lines):
        if re.match(r'\s*except\s*:', line):
            bare_except_count += 1
            issues.append({
                'line': i + 1,
                'severity': 'LOW',
                'type': 'BARE_EXCEPT',
                'msg': f"Line {i+1}: Bare 'except:' catches all exceptions including SystemExit",
                'code': line.strip()
            })
    
    # Issue 7: Check for potential race conditions in multi-threaded code
    if 'threading.Thread' in content or 'asyncio' in content:
        for i, line in enumerate(lines):
            if re.search(r'self\.\w+\s*=(?!=)', line) and 'lock' not in line.lower():
                # Potential race condition with shared state
                if 'self._' in line:
                    # Check if it's used elsewhere without synchronization
                    var_name = re.search(r'self\.(\w+)', line)
                    if var_name:
                        var_name = var_name.group(1)
                        # Count uses
                        uses = sum(1 for l in lines if f'self.{var_name}' in l and 'lock' not in l.lower())
                        if uses > 3:
                            issues.append({
                                'line': i + 1,
                                'severity': 'LOW',
                                'type': 'POTENTIAL_RACE_CONDITION',
                                'msg': f"Line {i+1}: Variable 'self.{var_name}' accessed {uses} times without apparent synchronization",
                                'code': line.strip()
                            })
                            break
    
    # Issue 8: Check for lambda in loops that capture variables
    for i, line in enumerate(lines):
        if re.search(r'lambda.*:\s*\w+\(.*\)', line) and 'for ' in ''.join(lines[max(0,i-3):i+3]):
            issues.append({
                'line': i + 1,
                'severity': 'MEDIUM',
                'type': 'LAMBDA_IN_LOOP',
                'msg': f"Line {i+1}: Lambda captures loop variable - may cause closure issues",
                'code': line.strip()
            })
    
    return issues

if __name__ == '__main__':
    issues = analyze()
    
    if not issues:
        print("✅ No bugs found!")
    else:
        # Sort by severity
        severity_order = {'CRITICAL': 0, 'HIGH': 1, 'MEDIUM': 2, 'LOW': 3}
        issues.sort(key=lambda x: (severity_order.get(x['severity'], 99), x['line']))
        
        print(f"Found {len(issues)} issue(s):\n")
        
        for issue in issues:
            print(f"[{issue['severity']}] {issue['type']} (Line {issue['line']})")
            print(f"  {issue['msg']}")
            print(f"  Code: {issue['code']}")
            print()
