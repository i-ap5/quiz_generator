import streamlit as st
import pdfplumber
import re
import os
import logging

# Setup basic logging to help debug in the terminal
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# ==============================================================================
# PARSER 1: FOR PDFs WITH "Ans." line (Your Provided Code)
# ==============================================================================
def parse_pdf_with_ans_lines(pdf_path):
    """
    Parses PDFs where the answer is explicitly written on a line starting with "Ans.".
    """
    logging.info("Using Parser 1 for PDFs with 'Ans.' lines.")
    full_text = ""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text(x_tolerance=2)
                if page_text:
                    full_text += page_text + "\n"
    except Exception as e:
        st.error(f"Error reading PDF file: {e}")
        logging.error(f"Failed to read PDF: {e}")
        return []

    # Clean the text to remove common headers and footers
    full_text = re.sub(r'Question Paper – \d+', '', full_text)
    full_text = re.sub(r'^\s*\d+\s*$', '', full_text, flags=re.MULTILINE)
    full_text = re.sub(r'\n{2,}', '\n', full_text)

    questions_data = []
    question_splitter = re.compile(r'\n(?=\d{1,3}\.\s)')
    answer_pattern = re.compile(r'Ans\.\s*\(?([a-zA-Z])\)?')
    question_blocks = question_splitter.split(full_text)
    
    for block in question_blocks[1:]:
        block = block.strip()
        answer_match = answer_pattern.search(block)
        if not answer_match: continue
        
        correct_letter = answer_match.group(1).lower()
        content = block[:answer_match.start()].strip()
        q_match = re.match(r'(\d+\.\s)(.*)', content, re.DOTALL)
        if not q_match: continue
            
        q_and_opts = q_match.group(2).strip()
        opt_start_match = re.search(r'\s[a-d][.)]', q_and_opts)
        if not opt_start_match: continue

        q_text = " ".join(q_and_opts[:opt_start_match.start()].strip().split())
        opts_text = q_and_opts[opt_start_match.start():].strip()
        
        opt_parts = re.split(r'([a-d])[.)]\s*', opts_text)
        opts_dict = {opt_parts[j].lower(): " ".join(opt_parts[j+1].strip().split()) for j in range(1, len(opt_parts), 2)}

        if correct_letter in opts_dict and q_text:
            questions_data.append({
                "question": q_text,
                "options": [opts_dict.get(c, '') for c in 'abcd'],
                "answer": opts_dict[correct_letter]
            })
            
    logging.info(f"Parser 1 found {len(questions_data)} questions.")
    return questions_data

# ==============================================================================
# PARSER 2: FOR PDFs WITH AN ANSWER TABLE AT THE END (Your Provided Code)
# ==============================================================================
def parse_pdf_with_answer_table(pdf_path):
    """
    Parses PDFs where answers are in a table at the end.
    """
    logging.info("Using Parser 2 for PDFs with an answer table.")
    questions = {}
    answer_map = {}

    try:
        with pdfplumber.open(pdf_path) as pdf:
            full_text = ""
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    full_text += page_text + "\n"
        
        answer_section_start = re.search(r'\nANSWERS\s*\n', full_text, re.IGNORECASE)
        main_content = full_text[:answer_section_start.start()] if answer_section_start else full_text
        answer_content = full_text[answer_section_start.start():] if answer_section_start else ""

        question_blocks = re.split(r'\n(?=\d{1,3}\.\s)', main_content)

        for block in question_blocks:
            block = block.strip()
            q_match = re.match(r'^(\d{1,3})\.\s+(.*)', block, re.DOTALL)
            if not q_match: continue

            q_num, content = q_match.groups()
            lines = content.split('\n')
            
            question_text, options_list, is_question_part = "", [], True
            
            for line in lines:
                line = line.strip()
                if re.match(r'^[a-c]\)\s', line):
                    is_question_part = False
                    options_list.append(re.sub(r'^[a-c]\)\s*', '', line))
                elif is_question_part:
                    question_text += " " + line
                elif options_list:
                    options_list[-1] += " " + line
            
            if question_text and len(options_list) > 0:
                questions[q_num] = {
                    "question": " ".join(question_text.strip().split()),
                    "options": [opt.strip() for opt in options_list]
                }
        
        if answer_content:
            answer_pairs = re.findall(r'(\d+)\s+([A-C])', answer_content)
            answer_map = {num: letter for num, letter in answer_pairs}

        if not answer_map:
            logging.error("Could not find or parse the answer table in the PDF.")
            return []

        final_data = []
        for q_num, q_data in questions.items():
            ans_letter = answer_map.get(q_num)
            if ans_letter:
                ans_index = ord(ans_letter.lower()) - 97
                if ans_index < len(q_data['options']):
                    q_data['answer'] = q_data['options'][ans_index]
                    final_data.append(q_data)
        
        logging.info(f"Parser 2 found {len(final_data)} questions.")
        return final_data

    except Exception as e:
        st.error(f"An error occurred during PDF parsing: {e}")
        logging.error(f"Parser 2 failed: {e}")
        return []

# ==============================================================================
# STREAMLIT APPLICATION
# ==============================================================================
def main():
    st.set_page_config(page_title="PDF Quiz Generator", page_icon="✈️", layout="centered")
    st.title("✈️ PDF Quiz Generator")

    # Initialize session state for all variables
    if 'state' not in st.session_state:
        st.session_state.state = 'initial'
        st.session_state.questions = []
        st.session_state.current_question = 0
        st.session_state.user_answers = []

    # --- STATE 1: Initial Upload Screen ---
    if st.session_state.state == 'initial':
        st.info("First, select the format of your PDF, then upload the file.")
        
        parser_choice = st.radio(
            "Select the PDF format:",
            ('Format 1: Answer after each question (e.g., "Ans. a")', 
             'Format 2: Answers are in a table at the end of the document'),
            key='parser_choice'
        )

        uploaded_file = st.file_uploader("Upload your PDF Quiz File", type="pdf")

        if uploaded_file:
            temp_dir = "uploads"
            os.makedirs(temp_dir, exist_ok=True)
            temp_file_path = os.path.join(temp_dir, uploaded_file.name)
            with open(temp_file_path, "wb") as f:
                f.write(uploaded_file.getbuffer())

            # Call the parser chosen by the user
            if 'Format 1' in parser_choice:
                st.session_state.questions = parse_pdf_with_ans_lines(temp_file_path)
            else:
                st.session_state.questions = parse_pdf_with_answer_table(temp_file_path)
            
            if st.session_state.questions:
                st.session_state.state = 'quiz_started'
                st.rerun()
            else:
                st.error("Could not find any valid questions using the selected parser. Please check the format and try again.")
        return

    # --- STATE 2: Quiz is Finished ---
    if st.session_state.state == 'finished':
        # Calculate score ONLY at the end
        score = 0
        for i, q in enumerate(st.session_state.questions):
            if i < len(st.session_state.user_answers) and st.session_state.user_answers[i] == q['answer']:
                score += 1
        
        st.success(f"## 🎯 Quiz Complete!")
        st.write(f"### Your Final Score: {score} out of {len(st.session_state.questions)}")

        with st.expander("Review Your Answers"):
             for i, q in enumerate(st.session_state.questions):
                user_answer = st.session_state.user_answers[i]
                correct_answer = q['answer']
                if user_answer == correct_answer:
                    st.markdown(f"**Q{i+1}: {q['question']}**\n\n✅ Your answer: `{user_answer}` (Correct)")
                else:
                    st.markdown(f"**Q{i+1}: {q['question']}**\n\n❌ Your answer: `{user_answer}`\n\nCorrect answer: `{correct_answer}`")
                st.markdown("---")
        
        if st.button("Take a New Quiz"):
            for key in list(st.session_state.keys()): del st.session_state[key]
            st.rerun()
        return

    # --- STATE 3 & 4: Answering and Feedback ---
    if st.session_state.state in ['quiz_started', 'show_feedback']:
        q_index = st.session_state.current_question
        q_data = st.session_state.questions[q_index]

        st.subheader(f"Question {q_index + 1} of {len(st.session_state.questions)}")
        st.markdown(f"<p style='font-size: 20px; font-weight: 500;'>{q_data['question']}</p>", unsafe_allow_html=True)
        
        valid_options = [opt for opt in q_data["options"] if opt]
        
        if st.session_state.state == 'quiz_started':
            with st.form(key=f"form_{q_index}"):
                user_choice = st.radio("Choose your answer:", options=valid_options, key=f"radio_{q_index}")
                submitted = st.form_submit_button("Check Answer")
                if submitted:
                    st.session_state.user_answers.append(user_choice)
                    st.session_state.state = 'show_feedback'
                    st.rerun()
        
        elif st.session_state.state == 'show_feedback':
            last_answer = st.session_state.user_answers[q_index]
            try:
                default_index = valid_options.index(last_answer)
            except (ValueError, IndexError):
                default_index = 0
            
            st.radio("Your Answer:", options=valid_options, index=default_index, disabled=True)
            
            correct_answer = q_data['answer']
            if last_answer == correct_answer:
                st.success("✅ Correct!")
            else:
                st.error(f"❌ Incorrect! The correct answer was: **{correct_answer}**")
            
            button_text = "Finish Quiz" if q_index + 1 == len(st.session_state.questions) else "Next Question"
            if st.button(button_text):
                if q_index + 1 < len(st.session_state.questions):
                    st.session_state.current_question += 1
                    st.session_state.state = 'quiz_started'
                else:
                    st.session_state.state = 'finished'
                st.rerun()

if __name__ == "__main__":
    main()