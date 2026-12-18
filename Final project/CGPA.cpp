#include "CGPA.h"
#include <iostream>
#include <fstream>
#include <iomanip>
#include <string>
#include <sstream>
#include <cstdlib> 

using namespace std;


int stoi(const std::string& str) {
    return std::atoi(str.c_str());
}

double calculateGPA(Semester &sem) {
    double totalPoints = 0.0;
    int totalCredits = 0;

    for (int i = 0; i < sem.numCourses; ++i) {
        totalPoints += sem.courses[i].gradePoint * sem.courses[i].creditHours;
        totalCredits += sem.courses[i].creditHours;
    }

    sem.gpa = (totalCredits == 0) ? 0.0 : totalPoints / totalCredits;
    return sem.gpa;
}

double calculateCGPA(Semester semesters[], int numSemesters) {
    double totalPoints = 0.0;
    int totalCredits = 0;

    for (int i = 0; i < numSemesters; ++i) {
        for (int j = 0; j < semesters[i].numCourses; ++j) {
            totalPoints += semesters[i].courses[j].gradePoint * semesters[i].courses[j].creditHours;
            totalCredits += semesters[i].courses[j].creditHours;
        }
    }

    return (totalCredits == 0) ? 0.0 : totalPoints / totalCredits;
}

void writeHeaderIfNeeded(ofstream &file) {
    file.seekp(0, ios::end);
    if (file.tellp() == 0) {
        file << left << setw(15) << "Name"
             << setw(12) << "Roll No"
             << setw(12) << "Semesters"
             << setw(10) << "GPA(s)"
             << "CGPA\n";
        file << string(60, '-') << "\n";
    }
}

void addStudent() {
    Student s;
    ofstream file("cgpa_data.txt", ios::app);

    writeHeaderIfNeeded(file);

    cout << "Enter student name: ";
    cin.ignore();
    getline(cin, s.name);

    cout << "Enter roll number: ";
    cin >> s.rollNo;

    cout << "Enter number of semesters: ";
    cin >> s.numSemesters;

    for (int i = 0; i < s.numSemesters; ++i) {
        cout << "\nSemester " << (i + 1) << ":\n";
        cout << "Enter number of courses: ";
        cin >> s.semesters[i].numCourses;

        for (int j = 0; j < s.semesters[i].numCourses; ++j) {
            cout << "Course " << (j + 1) << " name: ";
            cin >> s.semesters[i].courses[j].name;
            cout << "Credit hours: ";
            cin >> s.semesters[i].courses[j].creditHours;
            cout << "Grade point: ";
            cin >> s.semesters[i].courses[j].gradePoint;
        }

        calculateGPA(s.semesters[i]);
    }

    double cgpa = calculateCGPA(s.semesters, s.numSemesters);

    file << left << setw(15) << s.name
         << setw(12) << s.rollNo
         << setw(12) << s.numSemesters;

    for (int i = 0; i < s.numSemesters; ++i) {
        file << setw(10) << fixed << setprecision(2) << s.semesters[i].gpa;
    }

    file << fixed << setprecision(2) << cgpa << "\n";
    file.close();

    cout << "Student added successfully.\n";
}

void displayStudents() {
    ifstream file("cgpa_data.txt");
    string line;

    cout << "\n--- Stored Student Records ---\n";
    while (getline(file, line)) {
        cout << line << endl;
    }

    file.close();
}

void updateStudent() {
    int roll;
    cout << "Enter roll number to update: ";
    cin >> roll;

    ifstream file("cgpa_data.txt");
    ofstream temp("temp.txt");
    string line;
    bool found = false;

    
    temp << left << setw(15) << "Name"
         << setw(12) << "Roll No"
         << setw(12) << "Semesters"
         << setw(10) << "GPA(s)"
         << "CGPA\n";
    temp << string(60, '-') << "\n";

    int lineCount = 0;
    while (getline(file, line)) {
        ++lineCount;
        if (lineCount <= 2) continue; 

        stringstream ss(line);
        string name, rollStr;
        getline(ss, name, ' ');
        getline(ss, rollStr, ' ');

        int fileRoll = stoi(rollStr);

        if (fileRoll == roll) {
            found = true;
            Student s;
            s.rollNo = roll;

            cout << "Enter new name: ";
            cin.ignore();
            getline(cin, s.name);

            cout << "Enter number of semesters: ";
            cin >> s.numSemesters;

            for (int i = 0; i < s.numSemesters; ++i) {
                cout << "\nSemester " << (i + 1) << ":\n";
                cout << "Enter number of courses: ";
                cin >> s.semesters[i].numCourses;

                for (int j = 0; j < s.semesters[i].numCourses; ++j) {
                    cout << "Course " << (j + 1) << " name: ";
                    cin >> s.semesters[i].courses[j].name;
                    cout << "Credit hours: ";
                    cin >> s.semesters[i].courses[j].creditHours;
                    cout << "Grade point: ";
                    cin >> s.semesters[i].courses[j].gradePoint;
                }

                calculateGPA(s.semesters[i]);
            }

            double cgpa = calculateCGPA(s.semesters, s.numSemesters);

            temp << left << setw(15) << s.name
                 << setw(12) << s.rollNo
                 << setw(12) << s.numSemesters;
            for (int i = 0; i < s.numSemesters; ++i) {
                temp << setw(10) << fixed << setprecision(2) << s.semesters[i].gpa;
            }
            temp << fixed << setprecision(2) << cgpa << "\n";
        } else {
            temp << line << "\n";
        }
    }

    file.close();
    temp.close();
    remove("cgpa_data.txt");
    rename("temp.txt", "cgpa_data.txt");

    if (found)
        cout << "Student updated successfully.\n";
    else
        cout << "Student not found.\n";
}

void deleteStudent() {
    int roll;
    cout << "Enter roll number to delete: ";
    cin >> roll;

    ifstream file("cgpa_data.txt");
    ofstream temp("temp.txt");
    string line;
    bool found = false;

    
    temp << left << setw(15) << "Name"
         << setw(12) << "Roll No"
         << setw(12) << "Semesters"
         << setw(10) << "GPA(s)"
         << "CGPA\n";
    temp << string(60, '-') << "\n";

    int lineCount = 0;
    while (getline(file, line)) {
        ++lineCount;
        if (lineCount <= 2) continue; 

        stringstream ss(line);
        string name, rollStr;
        getline(ss, name, ' ');
        getline(ss, rollStr, ' ');

        int fileRoll = stoi(rollStr);

        if (fileRoll != roll) {
            temp << line << "\n";
        } else {
            found = true;
        }
    }

    file.close();
    temp.close();
    remove("cgpa_data.txt");
    rename("temp.txt", "cgpa_data.txt");

    if (found)
        cout << "Student deleted successfully.\n";
    else
        cout << "Student not found.\n";
}


