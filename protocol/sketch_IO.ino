
//const int relayPins[] = {2, 3, 4, 5, 6, 7, 8, 9}; // 假设我们有8个继电器连接到这些引脚 
const int relayPins1[] = {13, 12, 14, 27, 26, 25, 33, 32}; // 8个继电器连接到这些引脚 
const int numOfRelays1 = sizeof(relayPins1) / sizeof(relayPins1[0]); // 计算继电器数量  
const int relayPins2[] = {15, 2, 4, 16, 17, 5, 18, 19}; // 8个继电器连接到这些引脚 
const int numOfRelays2 = sizeof(relayPins2) / sizeof(relayPins2[0]); // 计算继电器数量  
unsigned char serialinData[9] = {}; // 从串口读取的数据
//udp通讯配置-----------------------------------------
#include <WiFi.h>  
#include <WiFiUdp.h>  
const char* ssid = "shapan";    // WiFi ssid
const char* password = "1029384756";   //WiFi password 
IPAddress staticIP(192, 168, 10, 91);  // 静态IP配置  
IPAddress gateway(192, 168, 10, 1);  // 静态网关
IPAddress subnet(255, 255, 255, 0);  // 静态子网掩码 
IPAddress dns(8, 8, 8, 8);   // 静态dns
IPAddress ComputerIP(192, 168, 10, 255);   // 返回ip
unsigned int localUdpPort = 8008;  // 本地UDP端口  
WiFiUDP udp;       //注册udp


void setup(void) {
   Serial.begin(115200);   //串口初始化

       // 设置静态IP  
     WiFi.config(staticIP, gateway, subnet,dns);  
     WiFi.begin(ssid, password);  
    while (WiFi.status() != WL_CONNECTED) {  
    delay(500);  
    Serial.print(".");  
  }  
  Serial.println("");  
  Serial.println("WiFi connected");  
  Serial.print("IP address: ");  
  Serial.println(WiFi.localIP());  
  udp.begin(localUdpPort);  
     //继电器状态初始化1
  for (int i = 0; i < numOfRelays1; i++) {  
    pinMode(relayPins1[i], OUTPUT); // 设置继电器引脚为输出模式  
    digitalWrite(relayPins1[i], LOW); // 初始化所有继电器为关闭状态  
  }  
     //继电器状态初始化2
  for (int i = 0; i < numOfRelays2; i++) {  
    pinMode(relayPins2[i], OUTPUT); // 设置继电器引脚为输出模式  
    digitalWrite(relayPins2[i], LOW); // 初始化所有继电器为关闭状态  
  }  
}

void loop(void) {

  int packetSize = udp.parsePacket();  
  if (packetSize) {  
    char packetBuffer[255];  // 缓冲区用于存储接收到的数据  
    int len = udp.read(packetBuffer, 255);  
    if (len > 0) {  
      packetBuffer[len] = 0;  
      Serial.print("Received UDP packet: ");  
      Serial.println(packetBuffer);  
  
      Serial.print(" from ");  
      if(len==9)
      {
         for (int i = 0; i < len; i++) {  
        Serial.print(packetBuffer[i], DEC);  
        serialinData[i]=packetBuffer[i];
      }
      datas();
     

      }
     
    }  
  } 
}

// 下面是接收部分

#define DATA_FIRST 0xAA     //帧头
#define DATA_SECOND 0x01   //地址码
#define DATA_LAST 0xBB     //帧尾
//AA   01    01     FF     FF   00     00    00    BB
//头  地址   功能   1灯    2灯   无      无    无    尾



void datas()
{
   
           if (serialinData[0] != DATA_FIRST)  //头
        {
            // 未收到合理的起始字节         
            return;
        }
        if (serialinData[1] != DATA_SECOND)  //地址
        {
            // 未收到合理的第二字节
            return;
        }
        if (serialinData[8] != DATA_LAST)   //尾
        {
            // 未收到合理的结束字节
            return;
        }

            // 第一组继电器-----------------------------------------------------------------------------------------------------

              // 将字符串转换为16进制数  
               long number1 = serialinData[3];  
      
               // 检查转换是否成功以及数字是否在有效范围内  
               if (number1 >= 0 && number1 < (1L << numOfRelays1)) {  
               // 控制继电器  
               for (int i = 0; i < numOfRelays1; i++) {  
                  digitalWrite(relayPins1[i], bitRead(number1, i)); // 根据接收到的位设置继电器状态  
                }  
             }
            
                // 第二组继电器-----------------------------------------------------------------------------------------------------

              // 将字符串转换为16进制数  
               long number2 = serialinData[4];  
      
               // 检查转换是否成功以及数字是否在有效范围内  
               if (number2 >= 0 && number2 < (1L << numOfRelays2)) {  
               // 控制继电器  
               for (int i = 0; i < numOfRelays2; i++) {  
                  digitalWrite(relayPins2[i], bitRead(number2, i)); // 根据接收到的位设置继电器状态  
                }  
             }
             //返回数据
              udp.beginPacket(ComputerIP,8009);
            udp.write(reinterpret_cast<const uint8_t*>(serialinData),9);//把数据写入发送缓冲区
            udp.endPacket();//发送数据
            
    
}

