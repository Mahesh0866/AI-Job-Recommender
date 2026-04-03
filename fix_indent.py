import sys

with open('frontend/pages/3_Profile.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

new_lines = []
for i, line in enumerate(lines):
    if i == 47:
        new_lines.append('# ── Create Modern Tabbed Navigation ──────────────────────────────\n')
        new_lines.append('tab_personal, tab_resume = st.tabs(["👤 Personal Info", "📄 Resume & Career Details"])\n\n')
        new_lines.append('with tab_personal:\n')
        new_lines.append('    st.markdown("<br>", unsafe_allow_html=True)\n')
        new_lines.append('    ' + line)
    elif 48 <= i <= 142:
        if line.strip() == '':
            new_lines.append(line)
        else:
            new_lines.append('    ' + line)
    elif i == 143:
        new_lines.append('\nwith tab_resume:\n')
        new_lines.append('    st.markdown("<br>", unsafe_allow_html=True)\n')
        new_lines.append('    ' + line)
    elif 144 <= i <= 258:
        if line.strip() == '':
            new_lines.append(line)
        else:
            new_lines.append('    ' + line)
    else:
        new_lines.append(line)

with open('frontend/pages/3_Profile.py', 'w', encoding='utf-8') as f:
    f.writelines(new_lines)
print("done")
