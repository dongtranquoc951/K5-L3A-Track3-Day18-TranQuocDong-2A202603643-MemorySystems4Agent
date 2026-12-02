# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ tên: Trần Quốc Đông.
- MSSV: 2A202603643.
- Repo: https://github.com/dongtranquoc951/K5-L3A-Track3-Day18-TranQuocDong-2A202603643-MemorySystems4Agent.

Từ root repository trong PowerShell:

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r lab/config/requirements.txt
.\.venv\Scripts\python.exe -X utf8 lab/tools/check_frozen.py
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py --smoke -q --basetemp .pytest_cache/recheck-smoke
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py lab/tests/autograder -q --basetemp .pytest_cache/recheck-core
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py lab/tests/student -q --basetemp .pytest_cache/recheck-student
.\.venv\Scripts\python.exe -X utf8 lab/tools/test_lab.py -q --basetemp .pytest_cache/recheck-all
.\.venv\Scripts\python.exe -X utf8 lab/src/benchmark.py
.\.venv\Scripts\python.exe -X utf8 lab/src/benchmark.py
~~~

Dùng --basetemp với thư mục riêng trong .pytest_cache vì thư mục pytest-of-tranq mặc định của Windows bị chặn quyền trong sandbox. Smoke chạy ngoài sandbox đã pass; những lần kiểm chứng sau sử dụng thư mục tạm trong checkout. Các lệnh đầy đủ, mã thoát, thời điểm GMT+7 và mã băm nguồn được ghi trong run-metadata.json. Kích hoạt môi trường không bắt buộc khi gọi trực tiếp python.exe như trên.

## Thiết kế CP1–CP3

### CP1: hồ sơ bền vững và compact memory

[memory_store.py](../../lab/src/memory_store.py) triển khai ba phần riêng:

1. estimate_tokens(text) = ceil(len(text.strip()) / 4). Chuỗi rỗng hoặc toàn khoảng trắng trả 0. Đây là ước lượng theo ký tự, dùng chung cho hai agent và mọi phép đo, không phải tokenizer của provider.
2. UserProfileStore đọc/ghi UTF-8, trả rỗng khi chưa có hồ sơ, edit đúng lần xuất hiện đầu và đo kích thước byte UTF-8. ID được kiểm tra và băm SHA-256 thành tên thư mục; hai ID khác chữ hoa/thường vẫn có đường dẫn khác trên Windows. Từ chối ID dạng đường dẫn và kiểm tra đường dẫn resolve còn nằm dưới root.
3. CompactMemoryManager quản lý messages, summary, compactions độc lập theo thread. Khi tổng token của summary và message vượt ngưỡng và có phần lịch sử cũ, phần cũ chuyển vào summary; keep_messages gần nhất được giữ nguyên nội dung, role và thứ tự.

Hồ sơ dùng các dòng Markdown có nhãn: Tên, Nơi ở hiện tại, Nghề nghiệp hiện tại, Style trả lời mong muốn, Mối quan tâm kỹ thuật, Đồ uống yêu thích, Món ăn yêu thích và Thú cưng. upsert_facts thay giá trị của field đã có, không nối cả fact cũ và mới. Nội dung viết tay ngoài các dòng field được giữ lại.

Extractor nhận lời khẳng định tiếng Việt theo các mẫu chung, không có tên/nghề/địa danh lấy từ expected_contains. Câu hỏi, yêu cầu recall, câu giả định, phủ định và một số hoạt động tạm thời được bỏ qua. Clause khẳng định mới sau correction được ưu tiên. Ví dụ, “không còn ở Bến Tre, giờ ... sống ở Bảo Lộc” chỉ cập nhật Bảo Lộc; nơi đi họp và nghề được nêu như câu đùa không thay fact thật.

Summary đọc lại các field của summary trước, cập nhật bằng lời user mới rồi giữ các ghi chú chủ đề đã rút ngắn. Tối đa sáu ghi chú, mỗi ghi chú tối đa 22 từ/140 ký tự, cộng các field fact. Summary không giữ nguyên toàn bộ văn bản cũ. Recent messages không bị cắt nội dung. Counter tăng sau mỗi lần thực sự chuyển message cũ vào summary, kể cả append assistant; không đồng nghĩa một lần compact cho mỗi lượt hội thoại.

### CP2: Baseline

[agent_baseline.py](../../lab/src/agent_baseline.py) lưu toàn bộ message của một cặp (user_id, thread_id) trong RAM. Response được tạo từ các khẳng định user trong thread đó; không đọc/ghi User.md. Thread mới không có dữ kiện từ thread trước, kể cả cùng user.

Cả hai agent dùng offline_response chung để tránh thay đổi logic trả lời giữa hai đối chứng. Agent trả dict gồm response, prompt_tokens và mode = offline. Thread chưa có lượt trả counter 0.

### CP3: Advanced

[agent_advanced.py](../../lab/src/agent_advanced.py) thực hiện đúng thứ tự:

1. Kiểm tra ID, trích fact và cập nhật User.md.
2. Append user vào compact memory.
3. Đo prompt gồm profile + summary + recent messages tại thời điểm sinh response.
4. Tạo response từ summary/recent và hồ sơ hiện tại.
5. Append assistant, cộng token user/assistant và tổng prompt.

Hồ sơ được đọc từ file mỗi lần trả lời, nên instance mới vẫn recall được. Profile hiện tại được ưu tiên hơn summary cũ: correction ở một thread khác không bị lịch sử cũ trong thread đang mở ghi đè. Định danh thread nội bộ là JSON của [user_id, thread_id], tránh trùng khi user khác dùng cùng tên thread. Counter công khai chỉ nhận thread_id nên cộng các phiên user biệt lập có cùng tên này; benchmark tạo các tên thread duy nhất.

## Hai bảng benchmark CP4

Bảng dưới được lấy từ [benchmark.txt](../../lab/results/benchmark.txt), không phải số liệu mẫu.

### Standard: 10 conversations / 101 training turns / 14 recall questions

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2841 | 12742 | 0.0000 | 1.0000 | 0 | 0 |
| Advanced | 3007 | 20506 | 1.0000 | 5.0000 | 422 | 0 |

### Long-context Stress: 1 conversation / 16 training turns / 3 recall questions

| Agent | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 2639 | 21946 | 0.0000 | 1.0000 | 0 | 0 |
| Advanced | 2684 | 8858 | 1.0000 | 5.0000 | 335 | 13 |

### Định nghĩa phép đo và giao thức

- Recall: chuẩn hóa NFC và casefold; đủ mọi expected substring = 1, có một phần = 0.5, không có hoặc expected rỗng = 0. Lấy trung bình trên các câu recall, không trung bình theo conversation.
- Quality: answer rỗng = 0; ngược lại Q = 4 × recall_points + I(số từ tách bằng khoảng trắng <= 120). Q thuộc [0, 5]. Câu trả lời gọn nhưng sai có thể được 1/5. Chỉ số này phụ thuộc recall substring, không phải điểm ngữ nghĩa độc lập hay đánh giá của LLM.
- Agent tokens only: tổng estimate(user) + estimate(assistant) của mọi lượt training và recall, mỗi message chỉ cộng một lần.
- Prompt tokens processed: tổng context trước từng response. Baseline cộng mọi message đã giữ, gồm user hiện tại. Advanced cộng profile + summary + từng message recent. Không cộng user hiện tại lần thứ hai. Không có system prompt trong responder offline; không tính role wrapper/provider overhead.
- Memory growth: tổng dung lượng các profile sau suite trừ trước suite của tất cả user; Baseline bằng 0.
- Compactions: tổng counter của toàn bộ training và recall threads.

Runner dùng TemporaryDirectory mới cho từng suite, state riêng cho mỗi agent, force_offline=True và live_mode=False. Mỗi conversation có thread training riêng. Hỏi recall ngay sau conversation đó; mỗi câu recall có thread mới riêng. Hồ sơ chỉ được giữ giữa các conversation của cùng suite. expected_contains chỉ đi vào scoring, không truyền vào agent.

[benchmark-repeat.txt](../../lab/results/benchmark-repeat.txt) giống benchmark.txt từng byte. Hai bộ raw-data và toàn bộ 39 file khóa giữ nguyên.

## Phân tích và test CP5

### Trade-off ngắn/dài và phép đối chứng compact

Ở Standard, Advanced xử lý 20,506 prompt token so với 12,742 của Baseline, tăng khoảng 60.9%. Thread ngắn chưa chạm ngưỡng compact mặc định 600 token; profile được chèn lại mỗi lượt tạo thêm chi phí, đổi lại recall qua phiên tăng từ 0 lên 1.

Ở Stress, Advanced xử lý 8,858 so với 21,946 prompt token, giảm khoảng 59.6%, với 13 compactions. Token user/assistant vẫn gần nhau: 2,684 so với 2,639. Hai chỉ số token khác nhau vì cùng lịch sử có thể bị xử lý lại nhiều lần trong prompt. Không suy từ các con số này ra hóa đơn, độ trễ hoặc chất lượng của một LLM thật.

Thí nghiệm riêng trong [compact-ablation.json](../../lab/results/compact-ablation.json) giữ nguyên agent Advanced và chỉ đổi ngưỡng compact:

| Biến thể | Agent tokens | Prompt tokens | Recall | Profile bytes | Compactions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 5681 | 70783 | 0 | 0 | 0 |
| Advanced, threshold 80 | 5679 | 7015 | 1 | 85 | 48 |
| Advanced, threshold 1000000000 | 5679 | 71199 | 1 | 85 | 0 |

Hai biến thể Advanced có cùng token hội thoại, recall và kích thước hồ sơ; bật compact giảm prompt khoảng 90.1%. Đây là đối chứng tách tác dụng compact khỏi tác dụng persistent profile. Input synthetic: một lượt giới thiệu “Mình tên là Ánh Nguyệt. Mình sống ở Bảo Lộc.”; tiếp theo 24 lượt, mỗi lượt lặp 18 lần “Trao đổi về vận hành hàng đợi và đo độ trễ xử lý.” kèm số thứ tự 0–23; cuối cùng recall tên/nơi ở trong thread mới. keep_messages = 2, state tạm riêng, cùng run_agent_benchmark. Giao thức và input còn được ghi trong metadata.

### Kiểm chứng

| Nhóm | Kết quả | Log |
| --- | ---: | --- |
| Smoke/hạ tầng | 20 passed | [pytest-smoke.txt](../../lab/results/pytest-smoke.txt) |
| Autograder CP1–CP4 | 27 passed | [pytest-core.txt](../../lab/results/pytest-core.txt) |
| Test cá nhân | 25 passed | [pytest-student.txt](../../lab/results/pytest-student.txt) |
| Toàn bộ | 72 passed | [pytest-all.txt](../../lab/results/pytest-all.txt) |
| File khóa | 39/39 khớp | [frozen.txt](../../lab/results/frozen.txt) |

Bốn test cốt lõi kiểm tra:

1. CRUD: file đúng nội dung/byte, edit một lần, đọc lại bằng store mới và tách user.
2. Compact: kích hoạt nhiều lần, giữ nguyên hai message cuối, summary giữ tên cũ qua các lần nén và nhỏ hơn lịch sử nguồn.
3. Cross-session recall: Baseline nhớ trong thread rồi quên ở thread mới; Advanced nhớ sau khi khởi tạo instance mới.
4. Prompt load dài: cùng input và cùng token hội thoại, Advanced compact có tổng prompt thấp hơn Baseline.

Các case ngoài dataset kiểm tra user dùng chung thread name, correction ở địa danh mới, NFD tiếng Việt, câu yêu cầu recall không có dấu hỏi, câu giả định/phủ định, token prompt không đếm đôi, correction ở thread khác thắng summary cũ, response lấy được fact chỉ có trong summary, và ID đường dẫn không an toàn. 25 là số case sau parametrization, không phải 25 hàm test.

Lỗi tìm được: câu “Nhắc lại giúp mình tên và style trả lời mình thích.” không có dấu hỏi bị extractor coi phần sau “mình tên” là tên mới. Ở lần benchmark đầu, Stress recall chỉ đạt 0.8333. Đã bỏ qua câu mệnh lệnh recall và từ nối ở đầu value; thêm test hồi quy đối chiếu cả response lẫn profile trước/sau. Chạy lại đạt 1.0000. Lỗi môi trường UTF-8 BOM do PowerShell ghi file cũng đã được sửa bằng UTF-8 không BOM/LF; test parse toàn bộ Python đã pass.

### Giới hạn

- Regex chỉ hỗ trợ một số cấu trúc tiếng Việt. Câu nhiều nghĩa, phủ định lồng nhau, địa danh viết tắt có dấu chấm, lời nói trích dẫn hoặc mệnh đề phức tạp có thể bị bỏ sót/phân loại sai.
- Schema có tám field; fact ngoài schema không được giữ bền vững đầy đủ. Interests/preference vẫn có thể chứa thông tin mang tính tình huống. Chưa có confidence gate hay memory decay.
- Summary giữ field ổn định và một số đoạn chủ đề ngắn, không đảm bảo giữ đủ mọi số liệu, ý nghĩa hoặc nội dung assistant đã nói. Test giữ fact người dùng không chứng minh bảo toàn toàn bộ nội dung news trong Stress.
- Recent messages có thể tự vượt ngưỡng; threshold là ngưỡng kích hoạt, không phải trần tuyệt đối. Giá trị field dài cũng có thể làm profile/summary lớn hơn.
- Substring recall có thể chấm cao response chứa mâu thuẫn. Test correction kiểm tra thêm việc không còn xuất hiện giá trị cũ; responder không nhắc lại các giá trị được gợi ý trong câu hỏi nếu hồ sơ không có.
- Responder offline chủ yếu trả lại field được hỏi hoặc xác nhận đã ghi nhận. Nhớ được preference “3 bullet” không đồng nghĩa đã đánh giá đầy đủ việc tuân thủ style trong mọi response.
- Chưa kiểm chứng ghi đồng thời từ nhiều process, khả năng crash giữa lúc ghi, live model hoặc đánh giá ngữ nghĩa bởi người dùng.

## Bonus và tự đánh giá

Không thực hiện bonus B1 confidence threshold, B2 memory decay hoặc B3 live mode: tự chấm bonus 0/10. Field config có sẵn không được tính là tính năng đã triển khai.

Tự đánh giá sơ bộ dựa trên artefact kỹ thuật, chưa phải điểm TA chấm:

| Tiêu chí | Tự chấm / tối đa | Căn cứ |
| --- | ---: | --- |
| C1 | 5/5 | Estimator chung, test chuỗi rỗng và xác định |
| C2 | 10/10 | CRUD, tách user, đường dẫn an toàn |
| C3 | 15/15 | Recent, summary kế thừa, đối chứng prompt load |
| C4 | 10/10 | Baseline đúng phạm vi nhớ và counter |
| C5 | 15/15 | Recall qua instance mới, profile trong prompt |
| C6 | 10/10 | Correction, noise, user/thread isolation |
| C7 | 10/10 | Sáu chỉ số, công thức và giới hạn |
| C8 | 10/10 | Giao thức recall mới, state sạch, lặp lại đúng |
| C9 | 5/5 | Bốn test cốt lõi và test hồi quy |
| C10 | 8/10 | Báo cáo/log có| 
| Tổng bắt buộc sơ bộ | 98/100 | |


## AI, tài liệu tham khảo và khó khăn

Tài liệu sử dụng: [CHECKPOINTS](../../docs/CHECKPOINTS.md), [contracts](../../docs/contracts.md), [student guide](../../docs/student_guide.md), [RULES](../../docs/RULES.md), [RUBRIC](../../docs/RUBRIC.md), [SUBMISSION](../../docs/SUBMISSION.md), scaffold và helper vi_text.py/model_provider.py/config.py được cấp. Không tham khảo lời giải ngoài repo hoặc chỉnh raw-data, autograder, checker, manifest.
