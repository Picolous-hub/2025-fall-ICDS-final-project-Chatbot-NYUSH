# -*- coding: utf-8 -*-

S_ALONE = 0
S_TALKING = 1

#==============================================================================
# Group class:
# member fields:
#   - An array of items, each a Member class
#   - A dictionary that keeps who is a chat group
# member functions:
#    - join: first time in
#    - leave: leave the system, and the group
#    - list_my_peers: who is in chatting with me?
#    - list_all: who is in the system, and the chat groups
#    - connect: connect to a peer in a chat group, and become part of the group
#    - disconnect: leave the chat group but stay in the system
#    - get_user_status: Returns all members and their chat status (New function)
#==============================================================================

class Group:

    def __init__(self):
        self.members = {}      # {name: status (S_ALONE or S_TALKING)}
        self.chat_grps = {}    # {group_key: [member1, member2, ...]}
        self.grp_ever = 0      # counter for unique group keys

    def join(self, name):
        """Adds a new member to the system in S_ALONE state."""
        self.members[name] = S_ALONE
        return

    def is_member(self, name):
        """Checks if a name is currently in the system."""
        return name in self.members.keys()

    def leave(self, name):
        """Removes a member from the system, disconnecting them from any group first."""
        self.disconnect(name)
        if name in self.members:
            del self.members[name]
        return

    def find_group(self, name):
        """Finds the chat group key a member belongs to."""
        found = False
        group_key = 0
        for k in self.chat_grps.keys():
            if name in self.chat_grps[k]:
                found = True
                group_key = k
                break
        return found, group_key

    def connect(self, me, peer):
        """Tries to connect two peers into a chat group."""
        
        # 1. Check if peer is in system
        if peer not in self.members:
            return False, 'Peer not found in system.'
            
        # 2. Check if peer is already talking
        if self.members[peer] == S_TALKING:
            return False, 'Peer is currently in a chat group.'

        # 3. Check if 'me' is already talking
        in_group, group_key = self.find_group(me)
        if in_group:
            # Should not happen if server logic is correct, but safe guard
            return False, 'You are already in a group.'

        # 4. Create new group or join existing peer's group (Peer is S_ALONE)
        
        # Create a new group key
        self.grp_ever += 1
        group_key = self.grp_ever
        
        # Initialize the new group
        self.chat_grps[group_key] = [me, peer]
        self.members[me] = S_TALKING
        self.members[peer] = S_TALKING
            
        return True, group_key

    def disconnect(self, me):
        """Disconnects a member from their current chat group."""
        in_group, group_key = self.find_group(me)
        
        if in_group:
            # Remove me from the group list
            self.chat_grps[group_key].remove(me)
            self.members[me] = S_ALONE
            
            # If only one member remains, remove the group and set the remaining member to S_ALONE
            if len(self.chat_grps[group_key]) == 1:
                peer = self.chat_grps[group_key].pop()
                self.members[peer] = S_ALONE
                del self.chat_grps[group_key]
        return

# -------------------------------------------------------------------
# 【关键修复】: 添加 get_user_status 方法
# -------------------------------------------------------------------
    def get_user_status(self):
        """
        返回一个字典，包含所有当前在线聊天客户端的名称和状态。
        格式: {name: status (S_ALONE 或 S_TALKING)}
        """
        return self.members
# -------------------------------------------------------------------
# 其他列表方法 (用于调试或命令行客户端)
# -------------------------------------------------------------------
    def list_all(self):
        """Returns a string representation of all members and chat groups."""
        full_list = "Users: ------------" + "\n"
        full_list += str(self.members) + "\n"
        full_list += "Groups: -----------" + "\n"
        full_list += str(self.chat_grps) + "\n"
        return full_list

    def list_all2(self, me):
        """Returns member and group lists as separate strings (for simplified client display)."""
        print("Users: ------------")
        print(self.members)
        print("Groups: -----------")
        print(self.chat_grps, "\n")
        member_list = str(self.members)
        grp_list = str(self.chat_grps)
        return member_list, grp_list

    def list_me(self, me):
        """Returns a list containing 'me' and all peers in my chat group."""
        # return a list, "me" followed by other peers in my group
        if me in self.members.keys():
            my_list = []
            my_list.append(me)
            in_group, group_key = self.find_group(me)
            if in_group == True:
                for member in self.chat_grps[group_key]:
                    if member != me:
                        my_list.append(member)
            return my_list
        else:
            return []