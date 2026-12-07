#include <cstddef>
#include <iostream>

/**
 * Definition for singly-linked list.
 */
struct ListNode {
    int val;
    ListNode *next;
    ListNode(int x) : val(x), next(NULL) {}
};

class Solution {
public:
  bool hasCycle(ListNode *head) {
//    head->next;
    (void)head;
    return false;
  }
};

int  main(void)
{
  Solution solution;
  std::cout << "address of pointer is " << std::endl;
    // Example 1: [3, 2, 0, -4], pos = 1
    {
        ListNode n1(3);
        ListNode n2(2);
        ListNode n3(0);
        ListNode n4(-4);

        n1.next = &n2;
        n2.next = &n3;
        n3.next = &n4;
        n4.next = &n2;

        std::cout << "Example 1: "
                  << std::boolalpha
                  << solution.hasCycle(&n1) << std::endl;
    }
  return 0;
}
