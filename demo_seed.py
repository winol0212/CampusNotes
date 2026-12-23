"""
Demo content seeding
====================
The public demo runs on a fresh (ephemeral) database, so without this the
notes library, assignments, timetable, papers, Important Topics, Focus
Areas and the doubt board all look empty and mock tests cannot start.

`seed_demo_content()` runs on EVERY boot (called from app.init_db, which
wsgi.py runs under gunicorn). Every row is keyed (title / body / natural
key) and only inserted when missing, so restarts never duplicate rows and
user-created data is never touched or wiped. The only fields refreshed on
later boots are demo deadlines / exam dates that have already passed, so
the demo never looks expired.
"""
import json
import os
from datetime import datetime, timedelta, date, time

from models import (db, User, Subject, Note, Assignment, Announcement,
                    Notification, Bookmark, Rating, Comment, QuizAttempt,
                    QuizAnswer, ExamSubject, SyllabusItem, PreviousPaper,
                    ImportantQuestion, Doubt, DoubtReply, TimetableEntry,
                    FacultySubject)
import tzutil
import ai_module

BRANCH, SEMESTER = 'MCA', 3

# --------------------------------------------------------------------- notes
# (subject code, unit, title, description, body) — bodies are written with
# clear definition sentences so the offline AI engine can build summaries,
# flashcards and quiz questions from them.
NOTES = [
    ('MCA301', 'Unit 1', 'Python Basics: Variables, Data Types and Control Flow',
     'Core Python syntax, data types, conditionals and loops with examples.',
     """Python is a high-level interpreted programming language known for readable syntax and a huge standard library. A variable is a named reference to a value stored in memory, and Python creates it the moment a value is assigned. Dynamic typing means the type of a variable is decided at runtime from the value it holds, so the same name can later hold a different type. An integer is a whole number such as 42, while a float is a number with a decimal point such as 3.14. A string is an immutable sequence of characters written inside single or double quotes. A boolean is a value that is either True or False and is used in every condition. A list is an ordered, mutable collection written with square brackets that can grow and shrink. A tuple is an ordered, immutable collection written with parentheses, often used for fixed records. A dictionary is a collection of key and value pairs that gives fast lookup by key. A set is an unordered collection of unique elements that removes duplicates automatically. Indentation is the whitespace at the start of a line, and Python uses it to define code blocks instead of braces. A conditional statement runs a block only when its condition is true, using if, elif and else. A for loop repeats a block once for every item in a sequence such as a list or a range. A while loop repeats a block for as long as its condition stays true, so the loop must change something to avoid running forever. The range function generates a sequence of integers and is commonly used to repeat an action a fixed number of times. String formatting with f-strings embeds values directly inside text, which makes output code short and clear. Type conversion changes a value from one type to another, for example int('25') turns text into a number. An operator is a symbol that performs an operation, such as addition, comparison or logical combination. Short-circuit evaluation means Python stops evaluating a logical expression as soon as the final result is known. A comment is text after a hash symbol that Python ignores, used to explain why code exists. Good naming makes programs self-documenting, so variables should describe the data they hold. Input from the user always arrives as a string, so numeric input must be converted before arithmetic. Errors such as SyntaxError and ValueError tell the programmer exactly where a program failed."""),
    ('MCA301', 'Unit 2', 'Functions, OOP and File Handling in Python',
     'Functions, classes, inheritance, exceptions and reading/writing files.',
     """A function is a reusable block of code that performs one task and can return a value to its caller. A parameter is the name listed in a function definition, while an argument is the actual value passed during a call. A default argument gives a parameter a fallback value when the caller does not supply one. A lambda is a small anonymous function written in a single expression, often passed to sorted or map. Recursion is a technique where a function calls itself with a smaller input until it reaches a base case. A class is a blueprint that defines the attributes and methods shared by its objects. An object is an instance of a class with its own attribute values. A constructor is the special __init__ method that runs automatically when an object is created. Encapsulation means bundling data with the methods that operate on it and hiding internal details. Inheritance lets a child class reuse and extend the behaviour of a parent class. Polymorphism means different classes can respond to the same method call in their own way. An exception is an error event that interrupts normal execution, such as dividing by zero. A try block contains risky code, and an except block handles the exception if one occurs. A module is a single Python file of reusable code, and a package is a folder of modules. File handling means opening a file, reading or writing its content, and closing it safely. The with statement opens a file and guarantees it is closed even when an error occurs. A list comprehension builds a new list in one readable line by combining a loop with an optional condition. A decorator is a function that wraps another function to add behaviour such as logging or timing. A generator yields values one at a time instead of building a whole list in memory. Virtual environments isolate project dependencies so different projects can use different library versions. Pip is the package installer used to download libraries from the Python Package Index."""),
    ('MCA302', 'Unit 1', 'DBMS Fundamentals and the Relational Model',
     'Why databases exist, keys, the relational model and ER diagrams.',
     """A database is an organised collection of related data stored so it can be retrieved and updated efficiently. A database management system is software that creates, stores, retrieves and secures data for many users at once. Data redundancy means the same fact is stored in several places, which wastes space and causes inconsistency. Data independence means applications do not break when the physical storage of data changes. A table is a two-dimensional structure of rows and columns that represents one entity type. A row, also called a tuple, is one record in a table, and a column, also called an attribute, is one property of that record. A primary key is a column or combination of columns that uniquely identifies every row in a table. A foreign key is a column that references the primary key of another table and links the two tables together. A candidate key is any minimal set of columns that could serve as the primary key. A super key is any set of columns that uniquely identifies a row, even if it contains extra columns. Entity integrity means no part of a primary key may ever be null. Referential integrity means every foreign key value must match an existing primary key value or be null. An entity is a real-world object such as a student, a book or an order. An entity-relationship diagram is a visual model showing entities, their attributes and the relationships between them. Cardinality describes how many rows of one table can relate to rows of another, such as one-to-many. A schema is the logical design of a database, while an instance is the actual data at one moment. A view is a virtual table produced by a stored query that shows only selected data. A transaction is a unit of work that must complete fully or not at all. Concurrency control allows many users to access the database at the same time without corrupting data. A data dictionary stores metadata, which is data describing the structure of the database itself."""),
    ('MCA302', 'Unit 2', 'SQL, Normalisation and Transactions',
     'SQL queries, joins, normal forms, ACID properties and indexing.',
     """SQL is the standard language used to define, query and update relational databases. A SELECT statement retrieves rows from one or more tables, and a WHERE clause filters those rows by a condition. A JOIN combines rows from two tables using a related column, most often a foreign key matching a primary key. An inner join returns only rows that match in both tables, while a left join keeps every row from the left table. GROUP BY collects rows with the same value so aggregate functions such as COUNT, SUM and AVG can summarise each group. HAVING filters groups after aggregation, whereas WHERE filters individual rows before grouping. A subquery is a query nested inside another query whose result is used by the outer query. Normalisation is the process of organising tables to reduce redundancy and prevent update anomalies. First normal form requires every cell to hold a single atomic value with no repeating groups. Second normal form removes partial dependency, where a column depends on only part of a composite key. Third normal form removes transitive dependency, where a column depends on another non-key column. Boyce-Codd normal form is a stricter version of third normal form used when keys overlap. An anomaly is a problem caused by poor table design, such as losing data when a row is deleted. ACID stands for atomicity, consistency, isolation and durability, the four guarantees of a reliable transaction. Atomicity means a transaction either happens completely or not at all. Isolation means concurrent transactions do not interfere with each other's intermediate results. Durability means committed data survives a crash or power failure. An index is a data structure that speeds up searching at the cost of extra storage and slower writes. A B-tree is the balanced tree structure most databases use to implement indexes. Deadlock happens when two transactions each wait for a lock held by the other, so neither can proceed."""),
    ('MCA303', 'Unit 1', 'HTML, CSS and Responsive Web Design',
     'Semantic HTML, the CSS box model, flexbox, grid and media queries.',
     """HTML is the markup language that structures content on a web page using elements and tags. A semantic element such as header, nav, main or footer describes the meaning of its content to browsers and search engines. An attribute adds extra information to an element, such as the href of a link or the src of an image. CSS is the stylesheet language that controls layout, colour, spacing and typography. A selector targets the elements a CSS rule applies to, by tag name, class or id. The box model describes every element as content surrounded by padding, a border and a margin. Padding is the space inside the border, while margin is the space outside it. Flexbox is a one-dimensional layout system that arranges items in a row or column and distributes free space. CSS grid is a two-dimensional layout system of rows and columns for whole page layouts. Responsive design means a page adapts its layout to phones, tablets and desktops. A media query applies CSS rules only when conditions such as screen width match. A breakpoint is the width at which a layout changes, for example stacking columns on a phone. Mobile-first design writes styles for small screens first and enhances them for larger screens. Accessibility means designing pages that everyone can use, including keyboard and screen-reader users. Alt text describes an image for people who cannot see it and for search engines. A form collects user input through fields such as text boxes, checkboxes and dropdowns. Validation checks input before submission, both in the browser for speed and on the server for safety. A hyperlink connects one page to another, which is the foundation of the web. Relative units such as percentages and rem scale with context, while pixels are fixed. Specificity decides which CSS rule wins when several rules target the same element."""),
    ('MCA303', 'Unit 2', 'JavaScript, the DOM and Client-Server Communication',
     'JavaScript essentials, DOM manipulation, events, fetch and JSON.',
     """JavaScript is the programming language that makes web pages interactive in the browser. The DOM, or Document Object Model, is the tree representation of a page that scripts can read and change. An event is an action such as a click, a key press or a form submission that code can react to. An event listener is a function registered to run when a specific event happens on an element. A callback is a function passed to another function to be called later. A promise represents a value that will be available in the future, such as data from a server. Async and await syntax lets asynchronous code read like ordinary step-by-step code. The fetch API sends HTTP requests from the browser and returns a promise for the response. JSON is a lightweight text format for exchanging structured data between client and server. HTTP is the protocol browsers and servers use to request and deliver resources. A GET request retrieves data, while a POST request sends data to create or change something. A status code summarises the result of a request, such as 200 for success and 404 for not found. Client-side rendering builds the page in the browser, while server-side rendering sends ready HTML. A cookie is a small piece of data the browser stores and sends back with later requests. Local storage keeps key and value pairs in the browser even after the tab is closed. AJAX means updating part of a page with server data without reloading the whole page. A framework such as React or Vue organises large interfaces into reusable components. Cross-site scripting is an attack where malicious script is injected into a page, so user input must always be escaped. HTTPS encrypts HTTP traffic so passwords and data cannot be read in transit. An API is a defined interface through which programs request services from each other."""),
    ('MCA304', 'Unit 1', 'Software Development Life Cycle and Agile Methods',
     'SDLC phases, waterfall, agile, scrum roles and requirement engineering.',
     """Software engineering is the disciplined application of engineering principles to building reliable software. The software development life cycle is the sequence of phases from planning through maintenance. Requirement engineering is the process of discovering, documenting and validating what a system must do. A functional requirement describes a behaviour the system must provide, such as generating a report. A non-functional requirement describes a quality such as performance, security or usability. The waterfall model completes each phase fully before starting the next, which suits fixed and well-understood requirements. Agile development delivers working software in short iterations and welcomes changing requirements. Scrum is an agile framework built around sprints, which are fixed-length iterations of one to four weeks. A product owner prioritises the backlog so the team always builds the most valuable features first. A scrum master removes obstacles and helps the team follow the process. A user story describes a feature from the user's viewpoint in one short sentence. A sprint backlog is the set of items the team commits to finish in the current sprint. A daily stand-up is a short meeting where each member shares progress, plans and blockers. A retrospective is a meeting after a sprint where the team improves its own way of working. Feasibility study checks whether a project is technically, economically and operationally practical. A prototype is an early working model used to clarify requirements with users. Version control records every change to code so teams can collaborate and undo mistakes. Git is the most widely used version control system, and a repository is where a project's history lives. Technical debt is the future cost created by quick shortcuts taken today. Maintenance is the phase after release where bugs are fixed and features are improved."""),
    ('MCA304', 'Unit 2', 'Software Testing, Quality and Project Management',
     'Testing levels, black-box and white-box testing, estimation and risk.',
     """Software testing is the process of executing a program to find defects before users do. Verification asks whether the product was built right, while validation asks whether the right product was built. Unit testing checks individual functions or classes in isolation. Integration testing checks that combined modules work together through their interfaces. System testing checks the complete application against its requirements. Acceptance testing is performed by users to confirm the system meets their needs. Black-box testing designs cases from requirements without looking at the internal code. White-box testing designs cases from the internal structure and logic of the code. Equivalence partitioning divides inputs into groups that should behave the same way, so one case per group is enough. Boundary value analysis tests values at the edges of ranges, where defects most often hide. Regression testing re-runs earlier tests to confirm new changes did not break existing behaviour. A test case records inputs, steps and the expected result so testing is repeatable. Code coverage measures how much of the code the tests actually execute. Quality assurance is the set of activities that prevent defects, while quality control detects them. Estimation predicts the time and cost of a project using techniques such as function points or story points. A Gantt chart shows tasks as bars on a timeline with their dependencies. Risk management identifies possible problems early and plans responses before they occur. Configuration management controls versions of code, documents and releases. A defect is a flaw in the software, while a failure is the visible wrong behaviour it causes. Continuous integration merges and tests code frequently so problems surface within hours."""),
    ('MCA305', 'Unit 1', 'Machine Learning Foundations and Supervised Learning',
     'Types of learning, regression, classification, overfitting and evaluation.',
     """Machine learning is a branch of artificial intelligence where systems learn patterns from data instead of explicit rules. Supervised learning trains a model on labelled examples where the correct answer is known. Unsupervised learning finds structure in unlabelled data, such as grouping similar customers. Reinforcement learning trains an agent through rewards and penalties for its actions. A feature is an input variable used for prediction, and a label is the output the model must predict. Training data is the examples a model learns from, while test data measures how well it generalises. Regression predicts a continuous number such as price or temperature. Classification predicts a category such as spam or not spam. Linear regression fits a straight line that minimises the squared error between predictions and actual values. Logistic regression predicts the probability that an example belongs to a class. A decision tree makes predictions through a sequence of yes-or-no questions on features. Overfitting happens when a model memorises training data and performs poorly on new data. Underfitting happens when a model is too simple to capture the real pattern. Cross-validation repeatedly splits data into training and validation parts for a reliable score. Accuracy is the fraction of predictions that are correct. Precision measures how many predicted positives were truly positive. Recall measures how many actual positives the model managed to find. A confusion matrix tabulates correct and incorrect predictions for every class. Feature scaling puts variables on comparable ranges so distance-based algorithms work fairly. Gradient descent is the optimisation method that adjusts model parameters step by step to reduce error."""),
    ('MCA305', 'Unit 2', 'Neural Networks, Clustering and Model Evaluation',
     'Perceptrons, backpropagation, k-means, PCA and bias-variance tradeoff.',
     """A neural network is a model of connected layers of simple units called neurons that transform inputs into predictions. A perceptron is the simplest neuron, computing a weighted sum of inputs followed by an activation function. An activation function introduces non-linearity so networks can learn complex patterns. The sigmoid function squashes values between zero and one, while ReLU returns zero for negative inputs. Backpropagation computes how much each weight contributed to the error so weights can be corrected. An epoch is one complete pass of the training data through the network. A learning rate controls how large each weight update step is during training. Deep learning uses networks with many hidden layers to learn features automatically from raw data. A convolutional neural network is specialised for images, using filters that detect edges and shapes. A recurrent neural network processes sequences such as text by remembering earlier steps. Clustering groups similar data points without labels, and k-means is the most common clustering algorithm. K-means repeatedly assigns points to the nearest centroid and recomputes each centroid. Dimensionality reduction compresses many features into fewer ones while keeping most information. Principal component analysis finds the directions of greatest variance in the data. The bias-variance tradeoff balances models that are too simple against models that are too sensitive. Regularisation penalises complexity to reduce overfitting, for example L1 and L2 penalties. A hyperparameter is a setting chosen before training, such as the number of trees or the learning rate. Data leakage happens when information from the test set influences training and inflates scores. An ensemble combines several models so their combined prediction is stronger than any single one. Random forest is an ensemble of decision trees trained on random subsets of data and features."""),
]

ASSIGNMENTS = [
    ('MCA301', 'Python Lab Record: Functions and OOP Programs', 6, 20,
     'Write and execute programs for: (1) a function that returns the factorial using recursion, '
     '(2) a BankAccount class with deposit, withdraw and balance methods, (3) reading a text file and '
     'counting word frequency with a dictionary. Submit the source code with output screenshots.'),
    ('MCA302', 'DBMS Assignment: Normalise the Library Database', 9, 20,
     'Given the unnormalised Library table shared in class, convert it step by step to 1NF, 2NF and 3NF. '
     'Show the functional dependencies at each stage and write SQL to create the final tables with primary '
     'and foreign keys.'),
    ('MCA303', 'Web Technologies Mini Project: Responsive Portfolio Page', 13, 25,
     'Build a responsive personal portfolio page using semantic HTML and CSS flexbox/grid. It must work on '
     'a 390px phone screen without horizontal scrolling, include a contact form with validation, and use at '
     'least one media query breakpoint.'),
    ('MCA304', 'Software Engineering Case Study: Agile vs Waterfall', 16, 15,
     'Pick a real software product and compare how it would be built with the waterfall model and with '
     'scrum. Cover requirement change, delivery schedule, risk and customer involvement in about 800 words.'),
    ('MCA305', 'Machine Learning Lab: Train and Evaluate a Classifier', 20, 25,
     'Train a decision tree and a logistic regression model on the dataset shared in class. Report accuracy, '
     'precision, recall and the confusion matrix for both, and explain which model you would deploy and why.'),
]

ANNOUNCEMENTS = [
    ('Internal assessment schedule for MCA Semester 3', True,
     'The first internal assessment for MCA Semester 3 begins next Monday. Python Programming and DBMS are '
     'on the first two days, followed by Web Technologies, Software Engineering and Machine Learning. '
     'Portions cover Units 1 and 2 of each subject. Check the Important Topics page for faculty-marked '
     'focus areas and the Previous Papers page for last year\'s questions.'),
    ('New notes uploaded for all Semester 3 subjects', False,
     'Fresh notes for Python Programming, DBMS, Web Technologies, Software Engineering and Machine '
     'Learning are now in the Notes Library. Open any note to get an AI summary, flashcards and a practice '
     'quiz, or try a timed mock test from the Exam Preparation section.'),
    ('Library and lab timings during exam week', False,
     'The central library will stay open until 9 PM during exam week, and the MCA computer lab is available '
     'for project work from 4 PM to 6 PM on weekdays. Please carry your ID card for entry.'),
    ('Doubt board: ask subject doubts any time', False,
     'Stuck on a topic? Post it on the Doubt Board with the related note selected. Classmates and faculty '
     'can reply, and you can also request an AI-suggested answer drawn from the note itself.'),
]

IMPORTANT = [
    ('MCA301', 'Explain functions, default arguments and recursion with an example program.', 10,
     'Show a recursive factorial and trace the calls.'),
    ('MCA301', 'Discuss classes, objects, inheritance and polymorphism in Python with code.', 10,
     'One class hierarchy example covers all four ideas.'),
    ('MCA302', 'Normalise a given table to 3NF, showing functional dependencies at each step.', 10,
     'State the rule each normal form removes.'),
    ('MCA302', 'Explain the ACID properties of transactions with a banking example.', 7,
     'Atomicity and durability are asked almost every year.'),
    ('MCA303', 'Compare flexbox and CSS grid, and explain responsive design with media queries.', 10,
     'Draw the layout at desktop and phone widths.'),
    ('MCA303', 'Explain the DOM, events and the fetch API with a small JavaScript example.', 7,
     'Mention promises and JSON in the answer.'),
    ('MCA304', 'Compare the waterfall model with agile scrum for a changing-requirements project.', 10,
     'Cover roles, sprints and customer involvement.'),
    ('MCA304', 'Differentiate black-box and white-box testing with equivalence partitioning.', 7,
     'Give one test-case example for each.'),
    ('MCA305', 'Explain overfitting, underfitting and cross-validation with diagrams.', 10,
     'Link each idea to training vs test accuracy.'),
    ('MCA305', 'Describe k-means clustering and principal component analysis.', 7,
     'Write the k-means steps in order.'),
]

PAPERS = [
    ('MCA301', 'Python Programming End-Term Question Paper 2025', 2025, 'End-term',
     ['Explain functions and default arguments in Python with an example program.',
      'Discuss classes, objects and inheritance in Python with suitable code.',
      'What is recursion? Write a recursive program to find the factorial of a number.',
      'Explain exception handling in Python using try, except and finally blocks.',
      'Describe file handling in Python with the with statement and an example.',
      'Differentiate between a list, a tuple, a set and a dictionary in Python.']),
    ('MCA301', 'Python Programming End-Term Question Paper 2024', 2024, 'End-term',
     ['Explain functions and default arguments in Python with an example program.',
      'What is recursion? Write a recursive program to find the factorial of a number.',
      'Discuss polymorphism in Python with a class hierarchy example.',
      'Explain list comprehensions and lambda functions with examples.',
      'Describe modules and packages in Python and how pip installs libraries.']),
    ('MCA302', 'DBMS End-Term Question Paper 2025', 2025, 'End-term',
     ['Normalise the given table to third normal form showing every step.',
      'Explain the ACID properties of transactions with a suitable example.',
      'Discuss primary key, foreign key and referential integrity with examples.',
      'Write SQL queries using joins, GROUP BY and HAVING for the given schema.',
      'Explain indexing and B-trees in a database management system.',
      'Draw an entity-relationship diagram for a library management system.']),
    ('MCA302', 'DBMS Mid-Term Question Paper 2025', 2025, 'Mid-term',
     ['Explain the ACID properties of transactions with a suitable example.',
      'Discuss primary key, foreign key and referential integrity with examples.',
      'Differentiate between a schema and an instance of a database.',
      'Explain data redundancy and data independence in a DBMS.']),
    ('MCA305', 'Machine Learning End-Term Question Paper 2025', 2025, 'End-term',
     ['Explain overfitting and underfitting in machine learning with diagrams.',
      'Describe the k-means clustering algorithm step by step.',
      'Discuss precision, recall and the confusion matrix with an example.',
      'Explain backpropagation in a neural network.',
      'Differentiate between supervised and unsupervised learning.']),
    ('MCA303', 'Web Technologies End-Term Question Paper 2025', 2025, 'End-term',
     ['Compare flexbox and CSS grid for responsive web layouts.',
      'Explain the DOM and event handling in JavaScript with an example.',
      'Discuss semantic HTML elements and why accessibility matters.',
      'Explain HTTP methods and status codes with examples.']),
]

# (day 0=Mon, start, end, subject, kind, room, teacher, reminder)
TIMETABLE = [
    (0, '09:00', '10:00', 'Python Programming', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (0, '10:00', '11:00', 'Database Management Systems', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (0, '11:15', '12:15', 'Web Technologies', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (0, '13:15', '15:15', 'Python Programming Lab', 'lab', 'MCA Lab 1', 'Dr. Priya Sharma', 'Keep your lab record ready.'),
    (1, '09:00', '10:00', 'Machine Learning', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (1, '10:00', '11:00', 'Software Engineering', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (1, '11:15', '12:15', 'Python Programming', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (1, '13:15', '15:15', 'DBMS Lab', 'lab', 'MCA Lab 2', 'Dr. Priya Sharma', 'Keep your observation / record book ready.'),
    (2, '09:00', '10:00', 'Web Technologies', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (2, '10:00', '11:00', 'Machine Learning', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (2, '11:15', '12:15', 'Database Management Systems', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (2, '13:15', '14:15', 'Software Engineering', 'tutorial', 'Room 301', 'Dr. Priya Sharma', 'Bring your case-study draft.'),
    (3, '09:00', '10:00', 'Software Engineering', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (3, '10:00', '11:00', 'Python Programming', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (3, '11:15', '12:15', 'Machine Learning', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (3, '13:15', '15:15', 'Web Technologies Lab', 'lab', 'MCA Lab 1', 'Dr. Priya Sharma', 'Keep your project files ready.'),
    (4, '09:00', '10:00', 'Database Management Systems', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (4, '10:00', '11:00', 'Web Technologies', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (4, '11:15', '12:15', 'Software Engineering', 'lecture', 'Room 301', 'Dr. Priya Sharma', ''),
    (4, '13:15', '15:15', 'Machine Learning Lab', 'lab', 'MCA Lab 2', 'Dr. Priya Sharma', 'Keep your observation / record book ready.'),
    (5, '09:00', '10:00', 'Python Programming', 'tutorial', 'Room 301', 'Dr. Priya Sharma', 'Doubt-clearing session: bring your questions.'),
    (5, '10:00', '11:00', 'Machine Learning', 'tutorial', 'Room 301', 'Dr. Priya Sharma', ''),
    (5, '11:15', '12:15', 'Database Management Systems', 'tutorial', 'Room 301', 'Dr. Priya Sharma', ''),
]

EXAMS = [  # (subject code, days from today, difficulty, [(syllabus item, done)])
    ('MCA301', 12, 2, [('Variables, data types and control flow', True),
                       ('Functions and recursion', True),
                       ('Classes, inheritance and polymorphism', False),
                       ('Exceptions and file handling', False)]),
    ('MCA302', 14, 3, [('Relational model and keys', True),
                       ('SQL joins and aggregation', True),
                       ('Normalisation up to 3NF', False),
                       ('Transactions, ACID and indexing', False)]),
    ('MCA305', 18, 3, [('Supervised vs unsupervised learning', True),
                       ('Regression and classification', False),
                       ('Overfitting and cross-validation', False),
                       ('Neural networks and k-means', False)]),
]

# Quiz history so Focus Areas has something honest to show for demo students.
QUIZ_HISTORY = [  # (topic, [correct? per attempt])
    ('Normalisation', [False, False, True]),
    ('Recursion', [False, True, False]),
    ('Flexbox', [True, True]),
    ('Overfitting', [False, False]),
    ('Transactions', [True, False, False]),
    ('Inheritance', [True, True, True]),
]

DOUBTS = [  # (note title, author username, body, resolved, [(reply author, body)])
    ('SQL, Normalisation and Transactions', 'student2',
     'I understand 1NF, but how do I spot a partial dependency for 2NF when the primary key has two columns?',
     False,
     [('faculty1', 'Check every non-key column against each part of the composite key separately. If a column '
                    'depends on only one part of the key, that is a partial dependency and the column moves to '
                    'its own table. Try it with the OrderItems example from the note.')]),
    ('Functions, OOP and File Handling in Python', 'student1',
     'When should I use inheritance instead of just creating an object of another class inside my class?',
     True,
     [('student2', 'Use inheritance for an "is-a" relationship, like Student is a Person. Use composition '
                   '(an object inside) for "has-a", like a Car has an Engine.'),
      ('faculty1', 'Exactly right. Prefer composition unless the child truly is a specialised version of the parent.')]),
    ('Machine Learning Foundations and Supervised Learning', 'student2',
     'My model gets 98% accuracy on training data but only 70% on test data. Is that overfitting?',
     False,
     [('faculty1', 'Yes, that gap is the classic sign of overfitting. Try cross-validation, simpler models, or '
                    'regularisation, and check the Focus Areas page after a mock test to track it.')]),
    ('HTML, CSS and Responsive Web Design', 'student1',
     'My page scrolls sideways on my phone. Which CSS property usually causes that?',
     False, []),
]


def _write_file(folder, filename, text):
    """(Re)create a seeded upload file if it is missing (ephemeral disks)."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, filename)
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
    return path


def seed_demo_content(upload_folder):
    """Insert any missing demo rows. Safe to run on every boot."""
    faculty = User.query.filter_by(username='faculty1').first()
    students = [User.query.filter_by(username=u).first() for u in ('student1', 'student2')]
    students = [s for s in students if s]
    subjects = {s.code: s for s in Subject.query.filter(Subject.code.isnot(None)).all()}
    if not faculty or not subjects:
        return
    now = tzutil.local_naive_now()  # demo deadlines are local wall times

    # Faculty teaches the demo subjects (also makes the timetable editor
    # default to MCA Sem 3 for faculty1).
    for sub in subjects.values():
        if sub.branch == BRANCH and sub.semester == SEMESTER and not FacultySubject.query.filter_by(
                user_id=faculty.id, subject_id=sub.id).first():
            db.session.add(FacultySubject(user_id=faculty.id, subject_id=sub.id))

    # ---- notes (with real files so download/view work) ----
    notes_by_title = {}
    for code, unit, title, desc, body in NOTES:
        sub = subjects.get(code)
        if not sub:
            continue
        filename = 'demo-' + title.lower().replace(' ', '-').replace(':', '').replace(',', '')[:60] + '.txt'
        _write_file(os.path.join(upload_folder, 'notes'), filename, title + '\n\n' + body + '\n')
        note = Note.query.filter_by(title=title).first()
        if not note:
            note = Note(title=title, description=desc, filename=filename, file_type='txt',
                        file_size=len(body), unit=unit, subject_id=sub.id, uploader_id=faculty.id,
                        branch=BRANCH, semester=SEMESTER, is_approved=True,
                        views=40 + len(title) % 60, downloads=8 + len(title) % 20,
                        extracted_text=body,
                        summary=ai_module.generate_summary(body),
                        important_topics=json.dumps(ai_module.identify_important_topics(body)),
                        exam_questions=json.dumps(ai_module.generate_exam_questions(body)))
            db.session.add(note)
            db.session.flush()
        notes_by_title[title] = note

    # ---- assignments (deadline refreshed only if the demo one has passed) ----
    for code, title, days, marks, desc in ASSIGNMENTS:
        sub = subjects.get(code)
        if not sub:
            continue
        deadline = (now + timedelta(days=days)).replace(hour=23, minute=59, second=0, microsecond=0)
        row = Assignment.query.filter_by(title=title).first()
        if not row:
            db.session.add(Assignment(title=title, description=desc, subject_id=sub.id,
                                      creator_id=faculty.id, branch=BRANCH, semester=SEMESTER,
                                      deadline=deadline, max_marks=marks))
        elif row.deadline and row.deadline < now:
            row.deadline = deadline

    # ---- announcements ----
    for title, important, content in ANNOUNCEMENTS:
        if not Announcement.query.filter_by(title=title).first():
            db.session.add(Announcement(title=title, content=content, author_id=faculty.id,
                                        target_role='all', branch=BRANCH, semester=SEMESTER,
                                        is_important=important))

    # ---- class timetable for MCA Sem 3 ----
    for day, start, end, subject, kind, room, teacher, reminder in TIMETABLE:
        st = time.fromisoformat(start)
        exists = TimetableEntry.query.filter_by(branch=BRANCH, semester=SEMESTER, day=day,
                                                start_time=st, subject=subject).first()
        if not exists:
            db.session.add(TimetableEntry(branch=BRANCH, semester=SEMESTER, day=day, start_time=st,
                                          end_time=time.fromisoformat(end), subject=subject, kind=kind,
                                          room=room, teacher=teacher, reminder=reminder or None,
                                          created_by=faculty.id))

    # ---- previous question papers (metadata + text + real file) ----
    for code, title, year, exam_type, questions in PAPERS:
        sub = subjects.get(code)
        if not sub:
            continue
        filename = 'demo-' + title.lower().replace(' ', '-')[:60] + '.txt'
        text = title + '\n\n' + '\n'.join(f'{i}. {q}' for i, q in enumerate(questions, 1)) + '\n'
        _write_file(os.path.join(upload_folder, 'papers'), filename, text)
        if not PreviousPaper.query.filter_by(title=title).first():
            db.session.add(PreviousPaper(subject_id=sub.id, title=title, year=year, exam_type=exam_type,
                                         filename=filename, file_type='txt', extracted_text=text,
                                         uploader_id=faculty.id, downloads=5 + len(title) % 15))

    # ---- Important Topics ----
    for code, question, marks, hint in IMPORTANT:
        sub = subjects.get(code)
        if sub and not ImportantQuestion.query.filter_by(question=question).first():
            db.session.add(ImportantQuestion(subject_id=sub.id, question=question, marks=marks,
                                             hint=hint, creator_id=faculty.id))

    # ---- per-student: exam planner + syllabus, quiz history (Focus Areas),
    #      bookmarks, ratings, notifications ----
    demo_notes = list(notes_by_title.values())
    for stu in students:
        for code, days, difficulty, items in EXAMS:
            sub = subjects.get(code)
            if not sub:
                continue
            exam = ExamSubject.query.filter_by(user_id=stu.id, name=sub.name).first()
            exam_date = tzutil.local_today() + timedelta(days=days)
            if not exam:
                exam = ExamSubject(user_id=stu.id, subject_id=sub.id, name=sub.name,
                                   exam_date=exam_date, difficulty=difficulty)
                db.session.add(exam)
                db.session.flush()
            elif exam.exam_date < tzutil.local_today():
                exam.exam_date = exam_date
            for pos, (item_title, done) in enumerate(items):
                if not SyllabusItem.query.filter_by(exam_id=exam.id, title=item_title).first():
                    db.session.add(SyllabusItem(exam_id=exam.id, title=item_title, done=done, position=pos))

        note_for_topic = {t: demo_notes[i % len(demo_notes)] for i, (t, _) in enumerate(QUIZ_HISTORY)} if demo_notes else {}
        for topic, results in QUIZ_HISTORY:
            if QuizAnswer.query.filter_by(user_id=stu.id, topic=topic).first():
                continue
            for correct in results:
                note = note_for_topic.get(topic)
                db.session.add(QuizAnswer(user_id=stu.id, note_id=note.id if note else None,
                                          topic=topic, correct=correct))
        if not QuizAttempt.query.filter_by(user_id=stu.id).first():
            db.session.add(QuizAttempt(user_id=stu.id, score=7, total=10))
            db.session.add(QuizAttempt(user_id=stu.id, score=8, total=10))

        for note in demo_notes[:3]:
            if not Bookmark.query.filter_by(user_id=stu.id, note_id=note.id).first():
                db.session.add(Bookmark(user_id=stu.id, note_id=note.id))
            if not Rating.query.filter_by(user_id=stu.id, note_id=note.id).first():
                db.session.add(Rating(user_id=stu.id, note_id=note.id, score=5))
        for title, message, link in [
                ('Welcome to CampusNotes',
                 'Notes, assignments, your class timetable and exam preparation are ready for MCA Semester 3.',
                 '/dashboard'),
                ('New notes uploaded',
                 'Fresh notes for all five Semester 3 subjects are in the Notes Library.', '/notes'),
                ('Internal assessment coming up',
                 'Check Important Topics and Previous Papers to start your revision.', '/important-questions')]:
            if not Notification.query.filter_by(user_id=stu.id, title=title).first():
                db.session.add(Notification(user_id=stu.id, title=title, message=message, link=link))

    # a couple of comments so note pages look alive
    if demo_notes and students:
        body = 'The definitions here made revision before the internal assessment much easier. Thank you!'
        if not Comment.query.filter_by(note_id=demo_notes[0].id, content=body).first():
            db.session.add(Comment(note_id=demo_notes[0].id, user_id=students[0].id, content=body))

    # ---- doubt board with replies ----
    users = {u.username: u for u in [faculty] + students}
    for note_title, author_name, body, resolved, replies in DOUBTS:
        note = notes_by_title.get(note_title)
        author = users.get(author_name)
        if not note or not author:
            continue
        doubt = Doubt.query.filter_by(note_id=note.id, body=body).first()
        if not doubt:
            doubt = Doubt(note_id=note.id, user_id=author.id, body=body, is_resolved=resolved)
            db.session.add(doubt)
            db.session.flush()
        for reply_author, reply_body in replies:
            ru = users.get(reply_author)
            if ru and not DoubtReply.query.filter_by(doubt_id=doubt.id, body=reply_body).first():
                db.session.add(DoubtReply(doubt_id=doubt.id, user_id=ru.id, body=reply_body))

    db.session.commit()
