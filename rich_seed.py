"""
Rich campus activity seeding
============================
Winol asked for CampusNotes to feel like a living campus: more students and
faculty, something in every section, and analytics that visibly show work
being done. This module adds that layer on top of demo_seed.py (basic demo
content) and imported_seed.py (Winol's real timetable/users/subjects).

Everything is idempotent and keyed (username / title / body / natural key):
running it on every boot inserts only what is missing and never duplicates
rows or wipes user data. Seeded activity timestamps are spread over the
past few weeks *relative to the boot date* (stored as naive UTC, displayed
in IST) and refreshed on each boot for seeded rows only, so the demo never
looks stale after a Render restart. All people here are clearly demo
accounts with the usual demo passwords (student123 / faculty123).
"""
import json
import os
from datetime import datetime, timedelta, time

from models import (db, User, Subject, Note, Assignment, Submission,
                    Announcement, Notification, Bookmark, Rating, Comment,
                    QuizAttempt, QuizAnswer, ExamSubject, SyllabusItem,
                    PlanSettings, StudySession, FlashcardReview,
                    PreviousPaper, ImportantQuestion, QuestionPrep,
                    FocusSession, Doubt, DoubtReply, FacultySubject)
import ai_module
import tzutil

BRANCH, SEMESTER = 'MCA', 3

# username, display name, role, branch, semester
NEW_FACULTY = [
    ('ananya', 'Dr. Ananya Rao', 'faculty', 'MCA', None),
    ('rohan', 'Prof. Rohan Shetty', 'faculty', 'MCA', None),
    ('divya', 'Dr. Divya Nair', 'faculty', 'MCA', None),
    ('karthik', 'Prof. Karthik Bhat', 'faculty', 'MCA', None),
    ('meera', 'Dr. Meera Pai', 'faculty', 'MCA', None),
]
NEW_STUDENTS = [
    ('aarav', 'Aarav Kumar'), ('isha', 'Isha Shetty'), ('neha', 'Neha Poojary'),
    ('rahul', 'Rahul Acharya'), ('sneha', 'Sneha D’Souza'), ('vikram', 'Vikram Rao'),
    ('priya', 'Priya Kamath'), ('arjun', 'Arjun Bhat'), ('kavya', 'Kavya Nayak'),
    ('manish', 'Manish Salian'), ('anjali', 'Anjali Prabhu'), ('deepak', 'Deepak Kotian'),
]
STUDENT_USERNAMES = (['student1', 'student2', 'sucheth']
                     + [u for u, _ in NEW_STUDENTS])          # 15 students
FACULTY_USERNAMES = (['faculty1', 'sweedle', 'akshatha']
                     + [u for u, *_ in NEW_FACULTY])          # 8 faculty

FACULTY_SUBJECTS = [
    ('faculty1', 'MCADB202'),  # demo_seed would add this next boot; do it now
    ('ananya', 'MCA301'), ('ananya', 'MCA305'),
    ('rohan', 'MCA303'), ('rohan', 'MCA304'),
    ('divya', 'MCACB103'), ('divya', 'MCA304'),
    ('karthik', 'MCADB202'), ('karthik', 'MCA302'),
    ('meera', 'MCA301'), ('meera', 'MCA303'),
]

# (subject code, unit, title, uploader, description, body)
NOTES = [
    ('MCA301', 'Unit 3', 'Python Data Structures in Practice: Lists, Dicts and Sets',
     'ananya', 'Choosing the right collection, comprehensions and common pitfalls.',
     """A list is an ordered mutable collection that is ideal when items have a sequence, such as marks in order of submission. A dictionary maps keys to values and gives average constant-time lookup, which makes it perfect for counting words or storing a student record. A set stores unique elements and answers membership questions very quickly, so it is used to remove duplicates. A tuple is immutable, which makes it safe to use as a dictionary key and for fixed records such as coordinates. A list comprehension builds a list in one readable expression by combining a loop, a condition and a transformation. A dictionary comprehension does the same for key and value pairs, for example squaring every number. Sorting with a key function lets Python order records by any field, such as sorting students by marks. The enumerate function gives both the index and the value while looping, which avoids manual counters. The zip function pairs items from two sequences together, such as names with their marks. Mutable default arguments are a classic Python pitfall because the same list is shared between calls. Copying a list with slicing creates a shallow copy, so nested objects are still shared. Choosing the right data structure is often the difference between a slow program and a fast one."""),
    ('MCA301', 'Unit 4', 'Working with Files, CSV and JSON in Python',
     'meera', 'Reading and writing text, CSV rows and JSON data safely.',
     """File handling in Python starts with open, which returns a file object connected to a path on disk. The with statement guarantees the file is closed when the block ends, even if an exception occurs. Reading a file line by line is memory efficient because only one line is held at a time. Writing text uses the write method, and the mode w overwrites while the mode a appends. CSV is a plain text format where each row is a line and fields are separated by commas. The csv module parses quoted fields correctly, which manual splitting cannot do reliably. A DictReader turns every CSV row into a dictionary keyed by the header names. JSON is a text format for nested data built from objects, arrays, strings, numbers and booleans. The json module converts Python dictionaries to JSON text with dumps and parses JSON back with loads. Encoding tells Python how bytes map to characters, and utf-8 is the safe default for Indian language text. Handling a missing file with try and except prevents a program from crashing on bad paths. Pathlib provides an object-oriented way to build and check file paths across operating systems."""),
    ('MCA302', 'Unit 3', 'Indexing, Query Optimisation and Concurrency Control',
     'akshatha', 'How indexes speed queries, execution plans, locks and schedules.',
     """An index is a data structure that lets the database find rows without scanning the whole table. A B-tree index keeps keys sorted in a balanced tree, so searching, inserting and deleting all stay logarithmic. A clustered index decides the physical order of rows, while a non-clustered index points to rows stored elsewhere. A composite index covers several columns and helps queries that filter on the leading columns. Query optimisation is the process by which the database chooses the cheapest execution plan for a query. An execution plan shows the steps, joins and indexes the database intends to use. A full table scan reads every row and is sensible only for small tables or when most rows are needed. Concurrency control ensures simultaneous transactions do not corrupt each other's results. A lock prevents other transactions from modifying data that is currently being changed. Two-phase locking acquires all locks before releasing any, which guarantees serialisable schedules. A schedule is serialisable when its result equals some one-at-a-time execution of the same transactions. Deadlock occurs when transactions wait for each other's locks in a cycle, and the database must abort one victim."""),
    ('MCA302', 'Unit 4', 'NoSQL Databases and When to Use Them',
     'karthik', 'Document, key-value and column stores compared with relational databases.',
     """NoSQL is a family of databases designed for flexible schemas and horizontal scaling across many servers. A document database stores JSON-like documents, which suits catalogues and user profiles that vary in shape. A key-value store maps a key directly to a value and is extremely fast for caching and sessions. A column-family store organises data by columns and handles huge write volumes such as sensor data. A graph database stores nodes and edges, which makes relationship queries such as friend suggestions natural. Horizontal scaling adds more machines, while vertical scaling makes one machine bigger. The CAP theorem says a distributed system can guarantee only two of consistency, availability and partition tolerance. Eventual consistency means replicas agree after a short delay rather than instantly. A relational database remains the best choice when data is structured and transactions must be strict, such as banking. Schema flexibility helps when requirements change quickly, but it moves validation responsibility into the application. Many real systems use polyglot persistence, combining a relational database with a cache and a document store. Choosing a database should follow the shape of the data and the questions asked of it."""),
    ('MCA303', 'Unit 3', 'Building Forms and Validating Input on the Web',
     'rohan', 'Form controls, HTML5 validation, server-side checks and usability.',
     """A web form collects user input through controls such as text fields, radio buttons, checkboxes and dropdowns. Every control needs a label so screen readers and clicking the label both work correctly. HTML5 validation attributes such as required, type email and pattern catch mistakes before submission. Client-side validation is fast and friendly, but it can be bypassed, so the server must always validate again. Server-side validation protects the database from invalid, duplicate or malicious input. A placeholder hints at the expected format but never replaces a proper label. Input types such as date, number and tel open the right keyboard on phones. Error messages should appear next to the field, explain the problem and say how to fix it. A CSRF token proves a form submission came from your own site and not from an attacker's page. Escaping user input before displaying it prevents cross-site scripting attacks. Autocomplete attributes help browsers fill names, emails and addresses accurately. Good forms ask only for information that is truly needed, because every extra field loses users."""),
    ('MCA303', 'Unit 4', 'Introduction to React: Components, Props and State',
     'meera', 'Component thinking, JSX, props, state and rendering lists.',
     """React is a JavaScript library for building user interfaces out of reusable components. A component is a function that returns a description of a piece of interface. JSX lets developers write markup-like syntax inside JavaScript, which is compiled to function calls. Props are read-only inputs passed from a parent component to a child. State is data a component remembers between renders, managed with the useState hook. When state changes, React re-renders the component and updates only the changed parts of the page. The virtual DOM is React's in-memory copy of the interface used to compute efficient updates. Rendering a list uses map, and every item needs a stable key so React can track identity. Event handling in React uses camelCase props such as onClick with a function value. Conditional rendering shows different elements based on state, for example a spinner while loading. Hooks are functions such as useState and useEffect that let components use state and side effects. Lifting state up means moving shared data to the nearest common parent component."""),
    ('MCA304', 'Unit 3', 'Requirements, UML Diagrams and Software Architecture',
     'rohan', 'Use cases, class and sequence diagrams, layered and MVC architecture.',
     """A use case describes how an actor achieves a goal with the system, step by step. A use case diagram shows actors, use cases and the system boundary at a glance. A class diagram shows classes, attributes, methods and relationships such as association and inheritance. A sequence diagram shows messages between objects over time, which reveals how a feature actually flows. An activity diagram models workflow with decisions, forks and parallel paths. Software architecture is the high-level structure of a system and the rules for how parts interact. Layered architecture separates presentation, business logic and data access so each can change independently. Model-View-Controller separates data, display and input handling, which keeps large web apps maintainable. A client-server architecture splits work between user devices and a central server. Microservices split an application into small independently deployable services. Architecture decisions trade off performance, security, cost and ease of change. Documenting architecture with diagrams helps new team members understand the system quickly."""),
    ('MCA304', 'Unit 4', 'DevOps, CI/CD and Software Maintenance',
     'divya', 'Continuous integration, deployment pipelines, monitoring and maintenance types.',
     """DevOps is a culture and set of practices that shorten the path from writing code to running it reliably. Continuous integration merges code frequently and runs automated tests on every change. Continuous delivery keeps the software always ready to release, and continuous deployment releases automatically. A pipeline is the automated sequence of build, test and deploy stages a change passes through. Version control with Git records history, branches isolate work, and pull requests review changes before merging. Containers package an application with its dependencies so it runs the same everywhere. Monitoring collects metrics and logs so teams notice failures before users report them. Corrective maintenance fixes defects found after release. Adaptive maintenance keeps software working when the environment changes, such as a new operating system. Perfective maintenance improves performance or adds features users request. Preventive maintenance refactors code to reduce future problems. Technical debt must be repaid through refactoring, or every new feature becomes slower to build."""),
    ('MCA305', 'Unit 3', 'Decision Trees, Random Forests and Gradient Boosting',
     'ananya', 'Tree models, ensembles, feature importance and tuning.',
     """A decision tree predicts by asking a sequence of questions that split the data into purer groups. Entropy measures impurity, and information gain measures how much a split reduces that impurity. The Gini index is another impurity measure that is faster to compute than entropy. A deep tree can memorise training data, so limiting depth or pruning controls overfitting. A random forest trains many trees on random subsets of rows and features and averages their votes. Bagging reduces variance by combining models trained on bootstrap samples. Boosting trains models one after another, each focusing on the errors of the previous ones. Gradient boosting builds trees that correct the residual errors of the ensemble so far. XGBoost and LightGBM are fast, regularised implementations of gradient boosting used in competitions and industry. Feature importance ranks which inputs influence predictions most, which helps explain a model. Hyperparameter tuning searches settings such as tree depth and learning rate using cross-validation. Tree ensembles handle mixed data types well and need little feature scaling."""),
    ('MCA305', 'Unit 4', 'Natural Language Processing Basics',
     'faculty1', 'Tokenisation, TF-IDF, sentiment analysis and word embeddings.',
     """Natural language processing lets computers understand and generate human language. Tokenisation splits text into units such as words or subwords for further processing. Stop words are common words like the and is that are often removed before analysis. Stemming reduces words to a root form, while lemmatisation uses vocabulary and grammar for a cleaner base. Bag of words represents a document by counting how often each word appears. TF-IDF weights words by how frequent they are in a document compared with the whole collection. Sentiment analysis classifies text as positive, negative or neutral, useful for reviews and feedback. Word embeddings represent words as dense vectors where similar meanings lie close together. A language model predicts the next word given previous words, which powers modern chatbots. Transformers use attention to weigh which words in a sentence matter for each other word. Named entity recognition finds people, places and organisations mentioned in text. Text classification assigns categories such as spam detection or topic labelling."""),
    ('MCACB103', 'Unit 2', 'Cryptography: Symmetric, Asymmetric and Hashing',
     'sweedle', 'Encryption types, RSA idea, digital signatures and hash functions.',
     """Cryptography protects information by transforming it so only authorised parties can read or verify it. Symmetric encryption uses the same secret key to encrypt and decrypt, and AES is the standard example. Asymmetric encryption uses a public key to encrypt and a private key to decrypt, which solves key exchange. RSA security rests on the difficulty of factoring large numbers into primes. A hash function produces a fixed-size fingerprint of data, and any small change alters the fingerprint completely. Hashing is one-way, so passwords are stored as hashes rather than plain text. Salting adds random data to each password before hashing so identical passwords produce different hashes. A digital signature proves who sent a message and that it was not altered. A certificate authority binds a public key to an identity so browsers can trust websites. TLS combines asymmetric and symmetric cryptography to secure web traffic efficiently. Key management covers generating, storing, rotating and revoking keys safely. Weak or reused passwords undermine even strong cryptography, so multi-factor authentication matters."""),
    ('MCACB103', 'Unit 3', 'Network Security: Firewalls, VPNs and Intrusion Detection',
     'divya', 'Firewalls, VPNs, IDS/IPS, phishing and secure habits.',
     """A firewall filters network traffic using rules based on addresses, ports and protocols. A packet-filtering firewall inspects headers, while a stateful firewall tracks ongoing connections. A virtual private network encrypts traffic between a device and a network, protecting it on public Wi-Fi. An intrusion detection system monitors traffic and alerts on suspicious patterns. An intrusion prevention system goes further and blocks malicious traffic automatically. Phishing tricks users into revealing credentials through fake messages and websites. Malware includes viruses, worms, trojans and ransomware that encrypts files for payment. Patch management installs security updates promptly to close known vulnerabilities. Network segmentation divides a network into zones so a breach cannot spread everywhere. The principle of least privilege gives every user only the access their role requires. Security logs record events so incidents can be investigated and audited. Regular backups, tested by restoring them, are the last defence against ransomware."""),
    ('MCADB202', 'Unit 1', 'Cloud Computing Models: IaaS, PaaS and SaaS',
     'karthik', 'Service and deployment models, elasticity and shared responsibility.',
     """Cloud computing delivers computing resources over the internet on demand with pay-as-you-go pricing. Infrastructure as a service rents virtual machines, storage and networks that you configure yourself. Platform as a service provides a runtime and tools so developers deploy code without managing servers. Software as a service delivers complete applications through the browser, such as email and office suites. A public cloud is shared infrastructure run by a provider such as AWS, Azure or Google Cloud. A private cloud is dedicated to one organisation, offering more control at higher cost. A hybrid cloud combines private and public clouds for flexibility and compliance. Elasticity means resources scale up during peak load and down when demand falls. Virtualisation lets one physical server run many isolated virtual machines through a hypervisor. Containers package applications with dependencies and start faster than virtual machines. The shared responsibility model splits security duties between the provider and the customer. Serverless computing runs functions on demand without provisioning servers at all."""),
    ('MCADB202', 'Unit 2', 'Deploying and Scaling Web Apps on the Cloud',
     'akshatha', 'Load balancing, auto-scaling, managed databases and cost control.',
     """Deploying a web application to the cloud means publishing code, configuration and data so users can reach it reliably. A load balancer distributes incoming requests across several servers so none is overloaded. Auto-scaling adds or removes server instances automatically based on traffic or CPU usage. A managed database service handles backups, patching and replication for you. Object storage keeps files such as images and backups cheaply with high durability. A content delivery network caches static files near users to reduce loading time. Environment variables keep secrets and configuration out of the code repository. Health checks let the platform detect a failed instance and route traffic away from it. Blue-green deployment runs two versions side by side so switching and rollback are instant. Cost control means choosing right-sized resources, using free tiers wisely and setting billing alerts. Monitoring dashboards track response time, errors and usage after deployment. Render, Vercel and similar platforms simplify deployment for student projects with free tiers."""),
]

# (subject code, title, creator, days ahead, marks, description)
ASSIGNMENTS = [
    ('MCA301', 'Python Assignment: CSV Marks Analyser', 'ananya', 5, 20,
     'Read a CSV of student marks, compute subject averages and the topper list with dictionaries, '
     'and write a summary report to a text file. Handle missing values safely.'),
    ('MCA302', 'DBMS Assignment: Indexing and Query Plans Lab', 'akshatha', 8, 20,
     'Create tables with and without indexes, run EXPLAIN on five queries, and compare execution '
     'plans and timings. Submit screenshots with your observations.'),
    ('MCA303', 'Web Technologies Assignment: Accessible Form Redesign', 'rohan', 11, 15,
     'Redesign the registration form shared in class with labels, HTML5 validation, inline error '
     'messages and full keyboard support. Test it at 390px width.'),
    ('MCA304', 'Software Engineering Assignment: UML for CampusNotes', 'divya', 14, 20,
     'Draw use case, class and sequence diagrams for the CampusNotes doubt board feature and write '
     'a one-page architecture note explaining your design choices.'),
    ('MCA305', 'Machine Learning Assignment: Random Forest vs Decision Tree', 'ananya', 17, 25,
     'Train a decision tree and a random forest on the shared dataset, tune max depth with '
     'cross-validation, and compare accuracy and feature importance.'),
    ('MCACB103', 'Cybersecurity Assignment: Password and Phishing Audit', 'sweedle', 7, 15,
     'Audit password practices in a sample scenario, explain hashing with salt, and design a '
     'phishing-awareness checklist for first-year students.'),
    ('MCADB202', 'Cloud Assignment: Deploy a Flask App with a Managed Database', 'karthik', 19, 25,
     'Deploy a small Flask application to a free cloud platform, connect a managed database through '
     'environment variables, and document scaling and cost choices.'),
]

ANNOUNCEMENTS = [
    ('Hackathon team registrations open for MCA', 'faculty1', True, 'all',
     'Registrations are open for the inter-college hackathon in Mangaluru. Teams of 3–4 from MCA '
     'can register with the placement cell by Friday. Problem statements cover campus '
     'automation, health and sustainability.'),
    ('Guest lecture: Careers in Data Analytics', 'ananya', False, 'student',
     'An industry guest lecture on data analytics careers, portfolio building and interview preparation '
     'will be held in the seminar hall. Bring your questions on internships and projects.'),
    ('Cloud and Cybersecurity unit tests next week', 'sweedle', True, 'student',
     'Unit tests for Principles of Cybersecurity and Cloud Computing are scheduled next week. Portions: '
     'Units 1–2. Check Important Topics for faculty-marked focus areas.'),
    ('Faculty meeting: internal assessment moderation', 'akshatha', False, 'faculty',
     'All MCA faculty are requested to attend the internal assessment moderation meeting. Please '
     'bring evaluated answer scripts and mark sheets for verification.'),
    ('New previous papers and important topics added', 'meera', False, 'all',
     'Previous question papers and Important Topics for Software Engineering, Cybersecurity and Cloud '
     'Computing are now available in Exam Preparation. Tick topics as you prepare them.'),
    ('Lab record submission reminder', 'rohan', False, 'student',
     'Python, DBMS and Web Technologies lab records must be submitted before the practical internal '
     'assessment. Incomplete records will not be signed on the day of the exam.'),
]

PAPERS = [
    ('MCA304', 'Software Engineering End-Term Question Paper 2025', 2025, 'End-term', 'rohan',
     ['Compare the waterfall model with agile scrum for a changing-requirements project.',
      'Draw a use case diagram and class diagram for a library management system.',
      'Explain continuous integration and continuous deployment with a pipeline diagram.',
      'Differentiate black-box and white-box testing with examples.',
      'Discuss layered architecture and the MVC pattern.']),
    ('MCA304', 'Software Engineering Mid-Term Question Paper 2025', 2025, 'Mid-term', 'divya',
     ['Explain functional and non-functional requirements with examples.',
      'Describe the roles in a scrum team and the purpose of a sprint.',
      'What is technical debt? How is it repaid?',
      'Explain equivalence partitioning and boundary value analysis.']),
    ('MCACB103', 'Principles of Cybersecurity End-Term Question Paper 2025', 2025, 'End-term', 'sweedle',
     ['Explain symmetric and asymmetric encryption with examples.',
      'Discuss hashing, salting and secure password storage.',
      'Explain firewalls, VPNs and intrusion detection systems.',
      'What is phishing? Suggest measures to protect users.',
      'Discuss security policies, procedures and compliance.']),
    ('MCACB103', 'Principles of Cybersecurity Mid-Term Question Paper 2025', 2025, 'Mid-term', 'divya',
     ['Differentiate data security and information security.',
      'Explain authentication and authorisation with examples.',
      'Discuss the CIA triad in information security.',
      'Explain digital signatures and certificate authorities.']),
    ('MCADB202', 'Cloud Computing End-Term Question Paper 2025', 2025, 'End-term', 'karthik',
     ['Compare IaaS, PaaS and SaaS with suitable examples.',
      'Explain virtualisation and hypervisors in cloud computing.',
      'Discuss elasticity, auto-scaling and load balancing.',
      'Explain the shared responsibility model in cloud security.',
      'Compare public, private and hybrid cloud deployment models.']),
    ('MCADB202', 'Cloud Computing Mid-Term Question Paper 2025', 2025, 'Mid-term', 'akshatha',
     ['Define cloud computing and list its essential characteristics.',
      'Explain containers and how they differ from virtual machines.',
      'Discuss object storage and content delivery networks.',
      'Explain serverless computing with an example.']),
    ('MCA305', 'Machine Learning Mid-Term Question Paper 2025', 2025, 'Mid-term', 'ananya',
     ['Explain overfitting and underfitting with diagrams.',
      'Compare decision trees and random forests.',
      'Discuss precision, recall and the confusion matrix.',
      'Explain cross-validation and why it is needed.']),
]

IMPORTANT = [
    ('MCA301', 'Explain dictionaries, sets and list comprehensions with programs.', 10, 'ananya',
     'Show word counting with a dictionary.'),
    ('MCA301', 'Discuss CSV and JSON handling in Python with the csv and json modules.', 7, 'meera',
     'DictReader and loads/dumps are the key points.'),
    ('MCA302', 'Explain B-tree indexing and how query optimisation chooses a plan.', 10, 'akshatha',
     'Compare a table scan with an index scan.'),
    ('MCA302', 'Compare SQL and NoSQL databases with suitable use cases.', 7, 'karthik',
     'Mention CAP theorem and eventual consistency.'),
    ('MCA303', 'Explain form validation on the client and the server, with CSRF protection.', 10, 'rohan',
     'Never trust client-side validation alone.'),
    ('MCA303', 'Discuss React components, props, state and hooks with an example.', 7, 'meera',
     'Show useState updating a counter.'),
    ('MCA304', 'Draw UML use case, class and sequence diagrams for a given system.', 10, 'rohan',
     'Actors outside the boundary, messages in time order.'),
    ('MCA304', 'Explain CI/CD pipelines and types of software maintenance.', 7, 'divya',
     'Corrective, adaptive, perfective, preventive.'),
    ('MCA305', 'Compare decision trees, random forests and gradient boosting.', 10, 'ananya',
     'Bagging reduces variance, boosting reduces bias.'),
    ('MCA305', 'Explain TF-IDF and sentiment analysis in NLP.', 7, 'faculty1',
     'Tokenisation and stop words come first.'),
    ('MCACB103', 'Explain symmetric vs asymmetric encryption and digital signatures.', 10, 'sweedle',
     'AES vs RSA, then how TLS combines both.'),
    ('MCACB103', 'Discuss firewalls, VPNs, IDS and protection against phishing.', 7, 'divya',
     'Least privilege and patching complete the answer.'),
    ('MCADB202', 'Compare IaaS, PaaS and SaaS and cloud deployment models.', 10, 'karthik',
     'One real example for each model.'),
    ('MCADB202', 'Explain load balancing, auto-scaling and managed databases.', 7, 'akshatha',
     'Link each idea to deploying a student project.'),
]

DOUBTS = [
    ('Python Data Structures in Practice: Lists, Dicts and Sets', 'aarav',
     'For counting word frequency, why is a dictionary better than checking a list every time?', True,
     [('ananya', 'Dictionary lookup is average O(1) because of hashing, while searching a list is O(n) '
                 'for every word. For a big file the difference is huge — try timing both in the lab.'),
      ('isha', 'I tried it on the marks CSV, dictionary version finished instantly. Thank you!')]),
    ('Indexing, Query Optimisation and Concurrency Control', 'neha',
     'If indexes make SELECT faster, why not index every column in the table?', True,
     [('akshatha', 'Every index slows down INSERT and UPDATE and uses storage. Index columns used in '
                   'WHERE, JOIN and ORDER BY, and check the execution plan before adding more.')]),
    ('Building Forms and Validating Input on the Web', 'rahul',
     'My form validation works in the browser. Is server-side validation still compulsory?', True,
     [('rohan', 'Yes. Anyone can bypass browser checks with curl or dev tools. The server is the last '
                'line of defence for your database — validate types, lengths and permissions there.')]),
    ('Requirements, UML Diagrams and Software Architecture', 'sneha',
     'In a sequence diagram, what is the difference between a synchronous and an asynchronous message?',
     False,
     [('divya', 'A synchronous message waits for a reply before continuing, shown with a filled '
                'arrowhead. An asynchronous message does not wait, shown with an open arrowhead.')]),
    ('Decision Trees, Random Forests and Gradient Boosting', 'vikram',
     'My random forest accuracy is lower than a single deep decision tree on the training data. Did I do something wrong?',
     True,
     [('ananya', 'Not necessarily — compare on test data, not training data. A deep tree memorises '
                 'training rows; the forest usually generalises better. Check cross-validation scores.')]),
    ('Cryptography: Symmetric, Asymmetric and Hashing', 'priya',
     'If hashing is one-way, how does the website check my password when I log in?', True,
     [('sweedle', 'It hashes the password you typed with the same salt and compares hashes. The '
                 'original password is never stored or recovered.')]),
    ('Cloud Computing Models: IaaS, PaaS and SaaS', 'arjun',
     'Is deploying on Render IaaS or PaaS? I only push code and it runs.', False,
     [('karthik', 'That is PaaS — the platform manages servers and runtime, you provide code and '
                  'configuration. Renting a raw virtual machine would be IaaS.')]),
    ('Deploying and Scaling Web Apps on the Cloud', 'kavya',
     'Why did my deployed app lose its SQLite data after a restart, and what should I use instead?',
     True,
     [('akshatha', 'Free-tier disks are ephemeral, so the file disappears on restart. Use a managed '
                   'database or keep SQLite as primary with a backup database snapshot, like this project does.'),
      ('sucheth', 'We discussed this in class — environment variables for the database URL, never in code.')]),
]

COMMENTS = [
    'Very clear notes, the examples helped me finish the assignment.',
    'Please add a few more practice questions from this unit.',
    'The summary at the top is perfect for last-minute revision.',
    'I revised this before the internal assessment, thank you!',
    'Could you upload the lab programs for this topic as well?',
    'The definitions are exam-ready. Bookmarked it.',
]

FEEDBACK = [
    'Good work. Presentation is neat; add output screenshots next time.',
    'Well structured. Explain your design choices in the viva.',
    'Correct approach. Watch edge cases and input validation.',
    'Excellent effort. Keep the same consistency in the next assignment.',
    'Good, but cite the references you used.',
]


def _utc_at(days_ago, hour_ist=10, minute=0):
    """Naive UTC timestamp for a moment `days_ago` at an IST wall time."""
    local = datetime.combine(tzutil.local_today() - timedelta(days=days_ago),
                             time(hour_ist, minute))
    return tzutil.wall_to_utc_naive(local)


def _write_file(folder, filename, text):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, filename)
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)


def _slug(title):
    return ''.join(c if c.isalnum() else '-' for c in title.lower()).strip('-')[:60]


def seed_rich_content(upload_folder):
    """Insert/refresh seeded campus activity. Safe to run on every boot."""
    # ------------------------------------------------------------- users
    users = {}
    for username, display, role, branch, semester in NEW_FACULTY:
        user = User.query.filter_by(username=username).first()
        if not user:
            user = User(username=username, email=f'{username}@campusnotes.edu',
                        full_name=display, role=role, branch=branch, semester=semester)
            user.set_password('faculty123')
            db.session.add(user)
            db.session.flush()
        users[username] = user
    for username, display in NEW_STUDENTS:
        user = User.query.filter_by(username=username).first()
        if not user:
            user = User(username=username, email=f'{username}@campusnotes.edu',
                        full_name=display, role='student', branch=BRANCH, semester=SEMESTER)
            user.set_password('student123')
            db.session.add(user)
            db.session.flush()
        users[username] = user
    for username in FACULTY_USERNAMES + STUDENT_USERNAMES:
        if username not in users:
            users[username] = User.query.filter_by(username=username).first()
    students = [users[u] for u in STUDENT_USERNAMES if users.get(u)]
    faculty = [users[u] for u in FACULTY_USERNAMES if users.get(u)]
    if not students or not faculty:
        return
    # Seeded accounts joined over the past month (admin activity feed).
    for i, username in enumerate(STUDENT_USERNAMES + FACULTY_USERNAMES):
        if users.get(username):
            users[username].created_at = _utc_at(28 - (i % 24), 9 + i % 8, (i * 7) % 60)

    subjects = {s.code: s for s in Subject.query.filter(Subject.code.isnot(None)).all()}
    for username, code in FACULTY_SUBJECTS:
        user, sub = users.get(username), subjects.get(code)
        if user and sub and not FacultySubject.query.filter_by(
                user_id=user.id, subject_id=sub.id).first():
            db.session.add(FacultySubject(user_id=user.id, subject_id=sub.id))

    # ------------------------------------------------------------- notes
    notes_by_title = {n.title: n for n in Note.query.all()}
    for i, (code, unit, title, uploader_name, desc, body) in enumerate(NOTES):
        sub, uploader = subjects.get(code), users.get(uploader_name)
        if not sub or not uploader:
            continue
        filename = 'rich-' + _slug(title) + '.txt'
        _write_file(os.path.join(upload_folder, 'notes'), filename, title + '\n\n' + body + '\n')
        note = notes_by_title.get(title)
        if not note:
            note = Note(title=title, description=desc, filename=filename, file_type='txt',
                        file_size=len(body), unit=unit, subject_id=sub.id,
                        uploader_id=uploader.id, branch=sub.branch or BRANCH,
                        semester=sub.semester or SEMESTER, is_approved=True,
                        extracted_text=body, summary=ai_module.generate_summary(body),
                        important_topics=json.dumps(ai_module.identify_important_topics(body)),
                        exam_questions=json.dumps(ai_module.generate_exam_questions(body)))
            db.session.add(note)
            db.session.flush()
            notes_by_title[title] = note
    # Every seeded note shows healthy engagement + a recent-ish date.
    # MCA engagement only: other branches are seeded by branch_seed.py and
    # must not collect MCA bookmarks/ratings/quiz history.
    all_notes = sorted((n for n in notes_by_title.values() if n.branch == BRANCH),
                       key=lambda n: n.title)
    for i, note in enumerate(all_notes):
        note.views = max(note.views or 0, 60 + (i * 37) % 240)
        note.downloads = max(note.downloads or 0, 12 + (i * 13) % 70)
        note.created_at = _utc_at(2 + (i * 3) % 24, 9 + i % 9, (i * 11) % 60)
        note.updated_at = note.created_at

    # ------------------------------------------------------- assignments
    now = tzutil.local_naive_now()
    for i, (code, title, creator_name, days, marks, desc) in enumerate(ASSIGNMENTS):
        sub, creator = subjects.get(code), users.get(creator_name)
        if not sub or not creator:
            continue
        deadline = (now + timedelta(days=days)).replace(hour=23, minute=59, second=0, microsecond=0)
        row = Assignment.query.filter_by(title=title).first()
        if not row:
            row = Assignment(title=title, description=desc, subject_id=sub.id,
                             creator_id=creator.id, branch=BRANCH, semester=SEMESTER,
                             deadline=deadline, max_marks=marks)
            db.session.add(row)
            db.session.flush()
        elif row.deadline and row.deadline < now:
            row.deadline = deadline
        row.created_at = _utc_at(3 + i * 2, 11, 15)
    db.session.flush()

    # Submissions + grades for every seeded assignment (demo/imported/rich).
    seeded_titles = {t for _, t, *_ in ASSIGNMENTS}
    import demo_seed, imported_seed  # titles only; no circular import at runtime
    seeded_titles |= {t for _, t, *_ in demo_seed.ASSIGNMENTS}
    seeded_titles.add('PCA ASSIGNMENT-1')
    assignments = [a for a in Assignment.query.all() if a.title in seeded_titles]
    for ai, assignment in enumerate(sorted(assignments, key=lambda a: a.title)):
        for si, stu in enumerate(students):
            if (si + ai) % 5 == 4:            # ~80% of the class submits
                continue
            filename = f'rich-sub-{assignment.id}-{stu.username}.txt'
            _write_file(os.path.join(upload_folder, 'submissions'), filename,
                        f'{assignment.title}\nSubmitted by {stu.full_name} ({stu.username})\n')
            graded = (si + ai) % 3 != 2       # most submissions are graded
            marks = round(assignment.max_marks * (0.62 + ((si * 7 + ai * 3) % 34) / 100), 1)
            submitted = _utc_at(1 + (si + ai * 2) % 16, 14 + si % 7, (si * 9) % 60)
            row = Submission.query.filter_by(assignment_id=assignment.id,
                                             student_id=stu.id).first()
            if not row:
                row = Submission(assignment_id=assignment.id, student_id=stu.id,
                                 filename=filename)
                db.session.add(row)
            row.submitted_at = submitted
            row.status = 'graded' if graded else 'submitted'
            row.marks = marks if graded else None
            row.feedback = FEEDBACK[(si + ai) % len(FEEDBACK)] if graded else None
            row.is_late = False

    # ----------------------------------------------------- announcements
    for i, (title, author_name, important, target, content) in enumerate(ANNOUNCEMENTS):
        author = users.get(author_name)
        if not author:
            continue
        row = Announcement.query.filter_by(title=title).first()
        if not row:
            row = Announcement(title=title, content=content, author_id=author.id,
                               target_role=target, branch=BRANCH, semester=SEMESTER,
                               is_important=important)
            db.session.add(row)
            db.session.flush()
        row.created_at = _utc_at(1 + i * 3, 10, 30)

    # ------------------------------------------------------------ papers
    for i, (code, title, year, exam_type, uploader_name, questions) in enumerate(PAPERS):
        sub, uploader = subjects.get(code), users.get(uploader_name)
        if not sub or not uploader:
            continue
        filename = 'rich-' + _slug(title) + '.txt'
        text = title + '\n\n' + '\n'.join(f'{j}. {q}' for j, q in enumerate(questions, 1)) + '\n'
        _write_file(os.path.join(upload_folder, 'papers'), filename, text)
        row = PreviousPaper.query.filter_by(title=title).first()
        if not row:
            row = PreviousPaper(subject_id=sub.id, title=title, year=year,
                                exam_type=exam_type, filename=filename, file_type='txt',
                                extracted_text=text, uploader_id=uploader.id)
            db.session.add(row)
            db.session.flush()
        row.downloads = max(row.downloads or 0, 18 + (i * 17) % 60)
        row.created_at = _utc_at(4 + i * 2, 12, 0)

    # --------------------------------------------------- important topics
    questions = []
    for i, (code, question, marks, creator_name, hint) in enumerate(IMPORTANT):
        sub, creator = subjects.get(code), users.get(creator_name)
        if not sub or not creator:
            continue
        row = ImportantQuestion.query.filter_by(question=question).first()
        if not row:
            row = ImportantQuestion(subject_id=sub.id, question=question, marks=marks,
                                    hint=hint, creator_id=creator.id)
            db.session.add(row)
            db.session.flush()
        row.created_at = _utc_at(2 + i, 13, 0)
        questions.append(row)
    db.session.flush()
    all_questions = (ImportantQuestion.query.join(Subject)
                     .filter(Subject.branch == BRANCH).all())
    for si, stu in enumerate(students):
        for qi, q in enumerate(all_questions):
            if (si + qi) % 3 == 0 and not QuestionPrep.query.filter_by(
                    user_id=stu.id, question_id=q.id).first():
                db.session.add(QuestionPrep(user_id=stu.id, question_id=q.id))

    # ------------------------------------------------------------ doubts
    for i, (note_title, author_name, body, resolved, replies) in enumerate(DOUBTS):
        note, author = notes_by_title.get(note_title), users.get(author_name)
        if not note or not author:
            continue
        doubt = Doubt.query.filter_by(note_id=note.id, body=body).first()
        if not doubt:
            doubt = Doubt(note_id=note.id, user_id=author.id, body=body, is_resolved=resolved)
            db.session.add(doubt)
            db.session.flush()
        doubt.is_resolved = resolved
        doubt.created_at = _utc_at(1 + i * 2, 16, 20)
        for j, (reply_name, reply_body) in enumerate(replies):
            ru = users.get(reply_name)
            if not ru:
                continue
            row = DoubtReply.query.filter_by(doubt_id=doubt.id, body=reply_body).first()
            if not row:
                row = DoubtReply(doubt_id=doubt.id, user_id=ru.id, body=reply_body)
                db.session.add(row)
                db.session.flush()
            row.created_at = _utc_at(max(0, i * 2 - j), 18, 5)

    # ------------------------------------------- bookmarks/ratings/comments
    for si, stu in enumerate(students):
        for ni, note in enumerate(all_notes):
            if (si + ni) % 4 == 0 and not Bookmark.query.filter_by(
                    user_id=stu.id, note_id=note.id).first():
                db.session.add(Bookmark(user_id=stu.id, note_id=note.id,
                                        created_at=_utc_at(1 + (si + ni) % 14, 20, 0)))
            if (si * 2 + ni) % 3 == 0 and not Rating.query.filter_by(
                    user_id=stu.id, note_id=note.id).first():
                db.session.add(Rating(user_id=stu.id, note_id=note.id,
                                      score=4 + (si + ni) % 2,
                                      created_at=_utc_at(1 + (si + ni) % 12, 19, 30)))
        for ci in range(2):
            note = all_notes[(si * 3 + ci * 7) % len(all_notes)]
            body = COMMENTS[(si + ci) % len(COMMENTS)]
            if not Comment.query.filter_by(note_id=note.id, user_id=stu.id, content=body).first():
                db.session.add(Comment(note_id=note.id, user_id=stu.id, content=body,
                                       created_at=_utc_at(1 + (si + ci * 5) % 15, 21, 10)))

    # ------------------------------------------------------- notifications
    for si, stu in enumerate(students):
        for title, message, link, days in [
                ('Assignment graded', 'Your recent assignment submission has been graded. '
                 'Open Assignments to see marks and feedback.', '/assignments', 1),
                ('New notes in your subjects', 'Fresh Unit 3 and Unit 4 notes were uploaded for '
                 'your Semester 3 subjects.', '/notes', 3),
                ('Important Topics updated', 'Faculty marked new likely-exam topics. '
                 'Tick them off as you prepare.', '/important-questions', 5),
                ('Mock test streak', 'Keep your streak going — take a 10-question mock test today.',
                 '/mock-test', 0)]:
            row = Notification.query.filter_by(user_id=stu.id, title=title).first()
            if not row:
                row = Notification(user_id=stu.id, title=title, message=message, link=link)
                db.session.add(row)
                db.session.flush()
            row.created_at = _utc_at(days + si % 3, 8, 45)
            row.is_read = days > 1
    for fi, fac in enumerate(faculty):
        for title, message, link, days in [
                ('New submissions to grade', 'Students submitted work for your assignments. '
                 'Open Assignments to review and grade.', '/assignments', 1),
                ('Doubt awaiting reply', 'A student doubt on your note is waiting for an answer.',
                 '/doubts', 2)]:
            row = Notification.query.filter_by(user_id=fac.id, title=title).first()
            if not row:
                row = Notification(user_id=fac.id, title=title, message=message, link=link)
                db.session.add(row)
                db.session.flush()
            row.created_at = _utc_at(days + fi % 2, 9, 15)
            row.is_read = days > 1

    # ------------------------------------------ exam prep / study activity
    subject_list = [subjects[c] for c in
                    ('MCA301', 'MCA302', 'MCA303', 'MCA304', 'MCA305', 'MCACB103', 'MCADB202')
                    if subjects.get(c)]
    topics_pool = ['Normalisation', 'Recursion', 'Flexbox', 'Overfitting', 'Transactions',
                   'Inheritance', 'Indexing', 'Cryptography', 'Cloud Models', 'UML Diagrams',
                   'Random Forests', 'React State', 'Form Validation', 'TF-IDF']
    for si, stu in enumerate(students):
        if not PlanSettings.query.filter_by(user_id=stu.id).first():
            db.session.add(PlanSettings(user_id=stu.id, daily_hours=2.5 + (si % 3) * 0.5,
                                        rest_weekday=6))
        exams = []
        for ei in range(3):
            sub = subject_list[(si + ei * 2) % len(subject_list)]
            exam_date = tzutil.local_today() + timedelta(days=9 + ei * 5 + si % 4)
            exam = ExamSubject.query.filter_by(user_id=stu.id, name=sub.name).first()
            if not exam:
                exam = ExamSubject(user_id=stu.id, subject_id=sub.id, name=sub.name,
                                   exam_date=exam_date, difficulty=1 + (si + ei) % 3)
                db.session.add(exam)
                db.session.flush()
            elif exam.exam_date < tzutil.local_today():
                exam.exam_date = exam_date
            exams.append(exam)
            for pos, item in enumerate(['Unit 1 core concepts', 'Unit 2 core concepts',
                                        'Unit 3 practice questions', 'Previous paper revision',
                                        'Mock test and weak-topic review']):
                if not SyllabusItem.query.filter_by(exam_id=exam.id, title=item).first():
                    db.session.add(SyllabusItem(exam_id=exam.id, title=item,
                                                done=pos < 2 + (si + ei) % 3, position=pos))
        # Study sessions: completed history + today + upcoming plan.
        for offset, done in [(6, True), (4, True), (2, True), (1, True), (0, si % 2 == 0),
                             (-1, False), (-3, False)]:
            exam = exams[offset % len(exams)] if offset >= 0 else exams[(-offset) % len(exams)]
            topic = f'{exam.name} revision block'
            day = tzutil.local_today() - timedelta(days=offset)
            if not StudySession.query.filter_by(user_id=stu.id, date=day, topic=topic).first():
                db.session.add(StudySession(user_id=stu.id, exam_id=exam.id, date=day,
                                            minutes=45 + (si % 3) * 15, topic=topic,
                                            kind='revision' if offset % 2 else 'study',
                                            done=done))
        # Flashcards due today / soon (spaced repetition).
        for ci in range(6):
            note = all_notes[(si * 2 + ci * 4) % len(all_notes)]
            key = f'rich-{note.id}-{ci}'[:24]
            if not FlashcardReview.query.filter_by(user_id=stu.id, note_id=note.id,
                                                   card_key=key).first():
                db.session.add(FlashcardReview(
                    user_id=stu.id, note_id=note.id, card_key=key,
                    question=f'What is the key idea of “{note.title}”?',
                    answer=(note.summary or note.description or note.title)[:300],
                    box=ci % 3, reps=1 + ci % 4,
                    due_date=tzutil.local_today() + timedelta(days=ci % 3)))
        # Quiz attempts on recent days -> XP, levels, streaks, leaderboard.
        for offset in (0, 1, 2, 4, 6, 9, 13):
            when = _utc_at(offset, 19, 0)
            score = 6 + (si + offset) % 5
            if not QuizAttempt.query.filter_by(user_id=stu.id, created_at=when,
                                               score=score, total=10).first():
                note = all_notes[(si + offset) % len(all_notes)]
                db.session.add(QuizAttempt(user_id=stu.id, note_id=note.id, score=score,
                                           total=10, created_at=when))
        for ti, topic in enumerate(topics_pool):
            when = _utc_at(1 + (ti + si) % 12, 19, 30)
            correct = (si + ti) % 4 != 0
            if not QuizAnswer.query.filter_by(user_id=stu.id, topic=topic,
                                              created_at=when, correct=correct).first():
                db.session.add(QuizAnswer(user_id=stu.id,
                                          note_id=all_notes[ti % len(all_notes)].id,
                                          topic=topic, correct=correct, created_at=when))
        # Focus-timer history -> study stats heat-map + streaks.
        if FocusSession.query.filter_by(user_id=stu.id).count() < 60:
            for offset in (0, 1, 2, 3, 5, 7, 9, 11, 14, 18):
                when = _utc_at(offset, 20, 0)
                minutes = 25 + ((si + offset) % 4) * 15
                if not FocusSession.query.filter_by(user_id=stu.id, created_at=when,
                                                    minutes=minutes).first():
                    db.session.add(FocusSession(user_id=stu.id, minutes=minutes,
                                                source='timer', created_at=when))

    db.session.commit()
